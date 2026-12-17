"""Pulls real markets (and their price history) from Polymarket and Kalshi
so the app has live data instead of only the hand-seeded demo markets.

Both exchanges expose this data with no API key / auth / wallet required:

  * Polymarket — market listings from the Gamma API
    (https://gamma-api.polymarket.com/markets), price history from the
    Data API's /v2/prices-history (the old CLOB /prices-history endpoint
    is retired — see POLYMARKET_PRICES_HISTORY_URL), keyed by outcome
    token id.
  * Kalshi — market listings from /trade-api/v2/markets (cursor-paginated),
    price history from /candlesticks (or /historical/.../candlesticks for
    markets that settled before Kalshi's historical cutover).

Design note: the fetch_* functions do network I/O; the parse_* functions
are pure (dict in, normalized dict out) specifically so they're testable
against fixture JSON without hitting the network — see
tests/test_ingest.py. If Polymarket or Kalshi tweak a field name, the
fix belongs in the matching parse_* function.

CAUTION: these response shapes are based on each exchange's published
docs as of when this was written, not verified against a live call from
this environment (its network egress doesn't reach either host). Each
parse_* function is defensive (tries a couple of plausible field-name
variants, skips rather than crashes on anything unexpected) and every
per-market failure is caught individually so one bad record never kills
the whole batch — but if the admin ingest endpoint logs parse warnings
after a real deploy, that's the first place to look.

Lessons from an earlier review pass, now fixed here (see git history /
README "Backtest" section for the full writeup of each):

  * Market.close_time is now actually stored (it was being parsed but
    silently dropped) — the backtest anchors on it instead of
    resolved_at, since resolved_at only records when *our own scheduler*
    noticed a resolution, which can be long after the real close and
    would otherwise leak look-ahead bias into the backtest.
  * A closed Polymarket market only gets an inferred resolved_outcome
    when its final price has clearly converged (<=0.02 or >=0.98) — a
    merely-closed-for-trading price sitting at, say, 0.6 is not a
    reliable stand-in for the real resolution and is left unresolved
    (status CLOSED) rather than guessed.
  * YES-side detection requires the outcome labels to literally be
    {"yes", "no"} — it no longer falls back to "assume index 0 is YES"
    for a market that isn't really framed as binary Yes/No, which used
    to mislabel things like two-team matchups.
  * fetch_polymarket_markets paginates (ordered by volume) instead of
    pulling a single page of 100 arbitrarily-ordered markets.
  * fetch_kalshi_markets scans open + closed + settled status, not just
    open — a market we're already tracking stops showing up in an
    open-only listing the instant it closes, so an open-only scan can
    never actually observe (or locally resolve) a transition.

Confirmed against a real live call to Kalshi's /trade-api/v2/markets
(this environment's own network can't reach it, but a live run from the
user's machine could) and fixed here:

  * Kalshi's integer-cents price fields (`last_price`, `yes_bid`,
    `yes_ask`) came back null on every sampled market — the real price
    lives in the decimal-dollar fields (`last_price_dollars`,
    `yes_bid_dollars`, `yes_ask_dollars`), already on a 0-1 scale. The
    cents fields are kept only as a defensive fallback.
  * A market's own `status` field is not literally "closed"/"settled" —
    querying status=closed returns markets with status "determined";
    status=settled returns "finalized". The old code's closed-check only
    matched "closed"/"settled"/"finalized" and silently missed every
    "determined" market.
  * Kalshi's "open" listing is currently dominated by multivariate
    "combo" markets (several underlying legs bundled under one ticker,
    flagged by an `mve_collection_ticker` field) rather than plain
    single-outcome binaries. These are skipped entirely now — parsing
    one as if it were a plain market merged all its legs' titles into
    one garbage string and had no meaningful single price.
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.models import ExternalPricePoint, Market, MarketStatus, Outcome
from app.services.market_service import resolve_market, slugify

logger = logging.getLogger("ingest")

POLYMARKET_GAMMA_URL = "https://gamma-api.polymarket.com/markets"
# The old CLOB /prices-history endpoint is retired (confirmed live: it now
# 404s/410s with {"error": "CLOB price history has been retired", ...})
# in favor of this Data API endpoint — different base URL, different
# param names (token_id instead of market), and a cursor-paginated
# {"data": [...], "pagination": {...}} response instead of {"history": [...]}.
POLYMARKET_PRICES_HISTORY_URL = "https://data-api.polymarket.com/v2/prices-history"
KALSHI_BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"

HTTP_TIMEOUT = 15.0


def _maybe_json(value):
    """Gamma API returns several fields (outcomes, outcomePrices,
    clobTokenIds) as JSON-encoded *strings* rather than native arrays.
    Decode if needed; pass through if it's already a list.
    """
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


_SHORT_UTC_OFFSET_RE = re.compile(r"([+-]\d{2})$")


def _parse_timestamp(value) -> Optional[datetime]:
    """Best-effort parse of a timestamp field from either exchange into a
    naive UTC datetime. Returns None rather than raising on anything
    missing or unparseable — a market just won't have a usable close_time
    (and so won't be eligible for the backtest) rather than crashing the
    ingest run.

    A live call turned up a real-world gotcha here: Polymarket's
    `closedTime` field came back as "2026-04-21 21:06:26+00" — a 2-digit
    UTC offset with no minutes. `datetime.fromisoformat()` only started
    accepting that loose a format in Python 3.11; on 3.9 (confirmed to be
    what's actually running on a real deploy of this app) it raises
    ValueError and this silently returned None, so every ingested
    market's close_time stayed null and nothing was ever eligible for the
    backtest — a second Python-version-dependent bug in the same family
    as the `X | None` one. Normalize a trailing bare `+HH`/`-HH` offset to
    `+HH:00` before parsing so this works on every supported Python
    version, not just whichever one happens to be testing it.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).replace(tzinfo=None)
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, str):
        normalized = _SHORT_UTC_OFFSET_RE.sub(r"\1:00", value.replace("Z", "+00:00"))
        try:
            return (
                datetime.fromisoformat(normalized)
                .astimezone(timezone.utc)
                .replace(tzinfo=None)
            )
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------
# Polymarket
# ---------------------------------------------------------------------


def parse_polymarket_market(raw: dict) -> Optional[dict]:
    """Normalize one Gamma API market object. Returns None if the record
    is missing something we can't work without (no YES/NO outcome pair).
    """
    outcomes = _maybe_json(raw.get("outcomes")) or []
    prices = _maybe_json(raw.get("outcomePrices")) or []
    token_ids = _maybe_json(raw.get("clobTokenIds")) or []

    if len(outcomes) != 2 or len(prices) != 2:
        return None  # not a binary YES/NO market (or malformed) — skip it

    # Require the outcome labels to actually BE a Yes/No pair rather than
    # just "two outcomes" — a two-team matchup or a threshold market also
    # has exactly two outcomes, and silently treating position 0 as "YES"
    # for those mislabels them. Skip anything that isn't unambiguously
    # Yes/No rather than guess.
    labels = {str(o).strip().lower() for o in outcomes}
    if labels != {"yes", "no"}:
        return None
    yes_index = next(i for i, o in enumerate(outcomes) if str(o).strip().lower() == "yes")

    try:
        yes_prob = float(prices[yes_index])
    except (TypeError, ValueError, IndexError):
        return None

    external_ref = raw.get("conditionId") or raw.get("condition_id") or raw.get("id")
    if not external_ref:
        return None

    yes_token_id = None
    if len(token_ids) == 2:
        yes_token_id = token_ids[yes_index]

    closed = bool(raw.get("closed"))
    resolved_outcome = None
    if closed:
        # "Closed" only means trading has stopped — it does NOT mean the
        # market has actually settled with a known winner (that can lag
        # behind closing, e.g. pending an oracle/UMA resolution). Only
        # trust the final price as a stand-in for the real outcome when
        # it has clearly converged; a closed-but-still-ambiguous price
        # (say, 0.6) is left unresolved rather than guessed, so we don't
        # auto-pay out local bets on a wrong assumption.
        if yes_prob >= 0.98:
            resolved_outcome = Outcome.YES
        elif yes_prob <= 0.02:
            resolved_outcome = Outcome.NO

    close_time = (
        raw.get("closedTime") or raw.get("closed_time")
        or raw.get("endDate") or raw.get("end_date")
    )

    return {
        "external_ref": str(external_ref),
        "yes_token_id": yes_token_id,
        "title": raw.get("question") or raw.get("title") or "Untitled market",
        "description": raw.get("description") or "",
        "category": (raw.get("category") or "general").lower(),
        "yes_prob": max(0.0, min(1.0, yes_prob)),
        "closed": closed,
        "resolved_outcome": resolved_outcome,
        "close_time": close_time,
    }


def fetch_polymarket_markets(limit: int = 100, closed: bool = False,
                              max_pages: int = 5) -> list[dict]:
    """Paginated Gamma API markets, ordered by volume (highest first) so
    a capped number of pages still covers the markets that actually
    matter rather than whatever the API's default ordering happens to
    return. `closed=True` fetches resolved markets instead of active ones
    (used by the backtest's backfill, and to catch markets that closed
    between polls).
    """
    parsed: list[dict] = []
    offset = 0
    for _ in range(max_pages):
        try:
            resp = httpx.get(
                POLYMARKET_GAMMA_URL,
                params={
                    "limit": limit,
                    "offset": offset,
                    "closed": str(closed).lower(),
                    "order": "volume",
                    "ascending": "false",
                },
                timeout=HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            raw_markets = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Polymarket markets fetch failed at offset %d: %s", offset, exc)
            break

        if not raw_markets:
            break

        for raw in raw_markets:
            try:
                p = parse_polymarket_market(raw)
            except Exception as exc:  # noqa: BLE001 — one bad record shouldn't kill the batch
                logger.warning("Skipping unparseable Polymarket market %r: %s", raw.get("id"), exc)
                continue
            if p:
                parsed.append(p)

        if len(raw_markets) < limit:
            break  # short page — that was the last one
        offset += limit
    return parsed


def fetch_polymarket_price_history(token_id: str, max_pages: int = 20) -> list[tuple[datetime, float]]:
    """(timestamp, yes_prob) pairs for one outcome token, oldest first.

    Uses the Data API's cursor pagination (`pagination.has_more` /
    `pagination.next_cursor`) to pull the full `interval=max` history
    rather than just the first page.
    """
    out: list[tuple[datetime, float]] = []
    cursor = None
    for _ in range(max_pages):
        params = {"token_id": token_id, "interval": "max"}
        if cursor:
            params["cursor"] = cursor
        try:
            resp = httpx.get(POLYMARKET_PRICES_HISTORY_URL, params=params, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Polymarket price history fetch failed for %s: %s", token_id, exc)
            break

        for point in data.get("data", []):
            try:
                ts = datetime.fromtimestamp(
                    int(point["timestamp"]), tz=timezone.utc
                ).replace(tzinfo=None)
                out.append((ts, max(0.0, min(1.0, float(point["price"])))))
            except (KeyError, TypeError, ValueError):
                continue

        pagination = data.get("pagination") or {}
        cursor = pagination.get("next_cursor")
        if not pagination.get("has_more") or not cursor:
            break
    return out


# ---------------------------------------------------------------------
# Kalshi
# ---------------------------------------------------------------------


def _kalshi_price(raw: dict, closed: bool) -> Optional[float]:
    """Pick a yes-probability out of whichever price fields Kalshi
    actually populated for this market.

    A live call against /trade-api/v2/markets showed `last_price`,
    `yes_bid`, and `yes_ask` (the integer-cents fields) null on every
    market sampled — the real price lived in the decimal-dollar fields
    (`last_price_dollars`, `yes_bid_dollars`, `yes_ask_dollars`), already
    on a 0-1 scale rather than 0-100 cents. Those are tried first; the
    cents fields are kept as a fallback in case some market or a future
    response shape still uses them.

    A `last_price_dollars` of exactly 0.0 on a still-open market usually
    means "no trade has happened yet", not a confirmed 0% probability —
    prefer the bid/ask midpoint there if there's a real one. Kalshi's
    default bid/ask once a market has no live order book left (e.g.
    already closed) collapses to the degenerate (0.0, 1.0) pair, which
    isn't a meaningful midpoint either, so that pair is ignored.
    """

    def _f(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    last_dollars = _f(raw.get("last_price_dollars"))
    if last_dollars is not None and (closed or last_dollars > 0):
        return last_dollars

    bid_d, ask_d = _f(raw.get("yes_bid_dollars")), _f(raw.get("yes_ask_dollars"))
    if bid_d is not None and ask_d is not None and not (bid_d == 0.0 and ask_d == 1.0):
        return (bid_d + ask_d) / 2

    if last_dollars is not None:
        return last_dollars  # open market, genuinely no price signal at all

    last_cents = _f(raw.get("last_price"))
    if last_cents is not None:
        return last_cents / 100.0

    bid, ask = _f(raw.get("yes_bid")), _f(raw.get("yes_ask"))
    if bid is not None and ask is not None:
        return (bid + ask) / 200.0

    return None


def parse_kalshi_market(raw: dict) -> Optional[dict]:
    """Normalize one Kalshi /markets object.

    Skips multivariate "combo" markets (several underlying legs bundled
    under one ticker, flagged by an `mve_collection_ticker` field) — a
    live call showed these currently dominate Kalshi's "open" listing,
    and parsing one as a plain binary market would merge all its legs'
    titles together into one garbage string with no single meaningful
    price.
    """
    ticker = raw.get("ticker")
    if not ticker:
        return None

    if raw.get("mve_collection_ticker"):
        return None

    status = (raw.get("status") or "").lower()
    # A live call showed a market's own `status` field is not literally
    # "closed"/"settled" — querying status=closed returns markets whose
    # status field says "determined"; status=settled returns "finalized".
    # The previous check here only matched "closed"/"settled"/"finalized"
    # and silently missed every "determined" market.
    closed = status in ("closed", "settled", "finalized", "determined")

    yes_prob = _kalshi_price(raw, closed)
    if yes_prob is None:
        return None

    result = (raw.get("result") or "").lower()
    resolved_outcome = None
    if closed and result in ("yes", "no"):
        resolved_outcome = Outcome.YES if result == "yes" else Outcome.NO

    return {
        "external_ref": ticker,
        "series_ticker": raw.get("series_ticker") or raw.get("event_ticker"),
        "title": raw.get("title") or raw.get("subtitle") or ticker,
        "description": raw.get("subtitle") or "",
        "category": (raw.get("category") or "general").lower(),
        "yes_prob": max(0.0, min(1.0, yes_prob)),
        "closed": closed,
        "resolved_outcome": resolved_outcome,
        "close_time": raw.get("close_time") or raw.get("expiration_time"),
    }


def fetch_kalshi_markets(
    max_pages: int = 5, limit: int = 100,
    statuses: tuple[str, ...] = ("open", "closed", "settled"),
) -> list[dict]:
    """Cursor-paginated /markets listing, parsed and flattened.

    Scans multiple statuses rather than just "open": once a market we're
    already tracking stops being "open" it would never appear in an
    open-only listing again, so an open-only scan can observe a market
    being created but can never observe it closing or settling — our own
    close/resolve handling in _upsert_market would simply never fire.
    """
    parsed: list[dict] = []
    seen_refs: set[str] = set()
    for status in statuses:
        cursor = None
        for _ in range(max_pages):
            params = {"limit": limit, "status": status}
            if cursor:
                params["cursor"] = cursor
            try:
                resp = httpx.get(f"{KALSHI_BASE_URL}/markets", params=params, timeout=HTTP_TIMEOUT)
                resp.raise_for_status()
                data = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Kalshi markets fetch failed (status=%s): %s", status, exc)
                break

            raw_markets = data.get("markets", [])
            if not raw_markets:
                break

            for raw in raw_markets:
                try:
                    p = parse_kalshi_market(raw)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Skipping unparseable Kalshi market %r: %s", raw.get("ticker"), exc)
                    continue
                if p and p["external_ref"] not in seen_refs:
                    seen_refs.add(p["external_ref"])
                    parsed.append(p)

            cursor = data.get("cursor")
            if not cursor:
                break
    return parsed


def fetch_kalshi_price_history(
    series_ticker: str, ticker: str,
    start_ts: Optional[int] = None, end_ts: Optional[int] = None,
) -> list[tuple[datetime, float]]:
    """(timestamp, yes_prob) candlestick closes, oldest first. Tries the
    live candlesticks endpoint first, then the historical one Kalshi uses
    for markets that settled before its historical-data cutover.

    A live call showed this endpoint flatly rejects a request with no
    `start_ts` ("Query argument start_ts is required, but not found") —
    it's not optional the way the old code assumed. Defaults to the 60
    days up to `end_ts` (or now) when the caller doesn't supply a window;
    with `period_interval=60` (hourly) that's comfortably under the
    endpoint's per-request candle cap while still covering far more than
    the backtest's snapshot lookback needs.
    """
    if end_ts is None:
        end_ts = int(datetime.now(timezone.utc).timestamp())
    if start_ts is None:
        start_ts = end_ts - 60 * 86400

    urls = [
        f"{KALSHI_BASE_URL}/series/{series_ticker}/markets/{ticker}/candlesticks",
        f"{KALSHI_BASE_URL}/historical/markets/{ticker}/candlesticks",
    ]
    for url in urls:
        try:
            resp = httpx.get(
                url,
                params={"period_interval": 60, "start_ts": start_ts, "end_ts": end_ts},
                timeout=HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            continue

        out = []
        for candle in data.get("candlesticks", []):
            try:
                ts = datetime.fromtimestamp(
                    int(candle["end_period_ts"]), tz=timezone.utc
                ).replace(tzinfo=None)
                close_cents = candle.get("price", {}).get("close")
                if close_cents is None:
                    continue
                out.append((ts, max(0.0, min(1.0, float(close_cents) / 100.0))))
            except (KeyError, TypeError, ValueError):
                continue
        if out:
            return out
    return []


# ---------------------------------------------------------------------
# Upsert + orchestration
# ---------------------------------------------------------------------

SEED_POOL_TOTAL = 1000.0  # synthetic pool size used only to seed a new ingested market's price


def _upsert_market(db: Session, source: str, parsed: dict) -> Market:
    market = (
        db.query(Market)
        .filter(Market.source == source, Market.external_ref == parsed["external_ref"])
        .first()
    )

    # The real exchange's own close/settlement timestamp — this is what
    # the backtest anchors its snapshot on (never resolved_at, which only
    # records when our own scheduler happened to notice the resolution).
    close_time = _parse_timestamp(parsed.get("close_time"))

    if market is None:
        market = Market(
            source=source,
            external_ref=parsed["external_ref"],
            slug=f"{source}-{slugify(parsed['title'])}-{parsed['external_ref']}"[:120],
            title=parsed["title"],
            description=parsed["description"],
            category=parsed["category"],
            close_time=close_time,
            # Seed the pool so our implied price starts at the real
            # exchange's price — see the Market.source docstring.
            yes_pool=round(parsed["yes_prob"] * SEED_POOL_TOTAL, 2),
            no_pool=round((1 - parsed["yes_prob"]) * SEED_POOL_TOTAL, 2),
        )
        db.add(market)
        db.flush()  # get an id before we touch related rows below
    else:
        # Keep metadata fresh, but never re-seed yes_pool/no_pool — once
        # created, local bets (or lack of them) drive this market's price.
        market.title = parsed["title"]
        market.description = parsed["description"]
        market.category = parsed["category"]
        if close_time is not None:
            market.close_time = close_time

    db.add(ExternalPricePoint(
        market_id=market.id,
        yes_prob=parsed["yes_prob"],
        timestamp=datetime.utcnow(),
    ))

    if parsed["closed"] and market.status != MarketStatus.RESOLVED:
        if parsed["resolved_outcome"] is not None:
            try:
                resolve_market(db, market, parsed["resolved_outcome"])
            except Exception as exc:  # noqa: BLE001 — never let one bad resolution abort the ingest run
                logger.warning("Auto-resolve failed for market %s: %s", market.slug, exc)
        else:
            # Closed but we couldn't tell who won (voided, ambiguous, etc.)
            # — stop taking new bets on it without guessing an outcome.
            market.status = MarketStatus.CLOSED

    return market


def run_polymarket_ingest(db: Session) -> int:
    """Returns the number of markets upserted."""
    count = 0
    for closed in (False, True):
        for parsed in fetch_polymarket_markets(closed=closed):
            try:
                _upsert_market(db, "polymarket", parsed)
                count += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to upsert Polymarket market %s: %s",
                                parsed.get("external_ref"), exc)
        db.commit()
    return count


def run_kalshi_ingest(db: Session) -> int:
    count = 0
    for parsed in fetch_kalshi_markets():
        try:
            _upsert_market(db, "kalshi", parsed)
            count += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to upsert Kalshi market %s: %s", parsed.get("external_ref"), exc)
    db.commit()
    return count


def run_full_ingest(db: Session) -> dict:
    """Runs both ingests independently — a failure in one provider's
    network call never blocks the other. Returns a small summary dict,
    logged/returned by the scheduler job and the admin endpoint alike.
    """
    result = {"polymarket": 0, "kalshi": 0, "errors": []}
    try:
        result["polymarket"] = run_polymarket_ingest(db)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Polymarket ingest failed")
        result["errors"].append(f"polymarket: {exc}")

    try:
        result["kalshi"] = run_kalshi_ingest(db)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Kalshi ingest failed")
        result["errors"].append(f"kalshi: {exc}")

    return result


def backfill_price_history(db: Session, market: Market) -> int:
    """One-off pull of a market's full price history from its exchange,
    used by the backtest script so resolved markets have more than just
    the handful of points collected since this app started polling them.
    Returns the number of history points added.
    """
    if market.source == "polymarket":
        # We don't persist the CLOB token id on Market (only external_ref,
        # the condition id) — re-fetch it from Gamma by condition id.
        #
        # A live call showed querying by condition_ids with no `closed`
        # filter returns zero matches for an already-resolved market —
        # Gamma's default here only surfaces still-open markets. Every
        # market this function is called for is RESOLVED (so definitely
        # closed on the exchange), so ask for closed=true explicitly.
        try:
            resp = httpx.get(
                POLYMARKET_GAMMA_URL,
                params={"condition_ids": market.external_ref, "closed": "true"},
                timeout=HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            matches = resp.json()
        except (httpx.HTTPError, ValueError):
            return 0
        if not matches:
            return 0
        parsed = parse_polymarket_market(matches[0])
        if not parsed or not parsed.get("yes_token_id"):
            return 0
        history = fetch_polymarket_price_history(parsed["yes_token_id"])
    elif market.source == "kalshi":
        # series_ticker isn't persisted either; derive it from the ticker's
        # conventional prefix (text before the last "-" segment) as a
        # best-effort fallback if we don't have it on hand.
        series_ticker = market.external_ref.rsplit("-", 1)[0]
        end_ts = (
            int(market.close_time.replace(tzinfo=timezone.utc).timestamp())
            if market.close_time else None
        )
        start_ts = end_ts - 60 * 86400 if end_ts is not None else None
        history = fetch_kalshi_price_history(
            series_ticker, market.external_ref, start_ts=start_ts, end_ts=end_ts,
        )
    else:
        return 0

    existing_ts = {p.timestamp for p in market.external_price_points}
    added = 0
    for ts, prob in history:
        if ts in existing_ts:
            continue
        db.add(ExternalPricePoint(market_id=market.id, yes_prob=prob, timestamp=ts))
        added += 1
    db.commit()
    return added
