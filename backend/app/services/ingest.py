"""Pulls real markets (and their price history) from Polymarket and Kalshi
so the app has live data instead of only the hand-seeded demo markets.

Both exchanges expose this data with no API key / auth / wallet required:

  * Polymarket — market listings from the Gamma API
    (https://gamma-api.polymarket.com/markets), price history from the
    CLOB API's /prices-history, keyed by outcome token id.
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
"""

import json
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.models import ExternalPricePoint, Market, MarketStatus, Outcome
from app.services.market_service import resolve_market, slugify

logger = logging.getLogger("ingest")

POLYMARKET_GAMMA_URL = "https://gamma-api.polymarket.com/markets"
POLYMARKET_CLOB_PRICES_URL = "https://clob.polymarket.com/prices-history"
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


# ---------------------------------------------------------------------
# Polymarket
# ---------------------------------------------------------------------


def parse_polymarket_market(raw: dict) -> dict | None:
    """Normalize one Gamma API market object. Returns None if the record
    is missing something we can't work without (no YES/NO outcome pair).
    """
    outcomes = _maybe_json(raw.get("outcomes")) or []
    prices = _maybe_json(raw.get("outcomePrices")) or []
    token_ids = _maybe_json(raw.get("clobTokenIds")) or []

    if len(outcomes) != 2 or len(prices) != 2:
        return None  # not a binary YES/NO market (or malformed) — skip it

    # Outcomes are usually already ["Yes", "No"] in that order, but don't
    # assume it — find the YES index explicitly.
    try:
        yes_index = next(i for i, o in enumerate(outcomes) if str(o).strip().lower() == "yes")
    except StopIteration:
        yes_index = 0  # fall back to position 0 rather than dropping the market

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
        # Settled binary markets converge to ~1.0 / ~0.0; treat the YES
        # side as the winner if its final price is clearly the higher one.
        resolved_outcome = Outcome.YES if yes_prob >= 0.5 else Outcome.NO

    close_time = raw.get("endDate") or raw.get("end_date")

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


def fetch_polymarket_markets(limit: int = 100, closed: bool = False) -> list[dict]:
    """One page of Gamma API markets. `closed=True` fetches resolved
    markets instead of active ones (used by the backtest's backfill, and
    to catch markets that closed between polls).
    """
    try:
        resp = httpx.get(
            POLYMARKET_GAMMA_URL,
            params={"limit": limit, "closed": str(closed).lower()},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        raw_markets = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Polymarket markets fetch failed: %s", exc)
        return []

    parsed = []
    for raw in raw_markets:
        try:
            p = parse_polymarket_market(raw)
        except Exception as exc:  # noqa: BLE001 — one bad record shouldn't kill the batch
            logger.warning("Skipping unparseable Polymarket market %r: %s", raw.get("id"), exc)
            continue
        if p:
            parsed.append(p)
    return parsed


def fetch_polymarket_price_history(token_id: str) -> list[tuple[datetime, float]]:
    """(timestamp, yes_prob) pairs for one outcome token, oldest first."""
    try:
        resp = httpx.get(
            POLYMARKET_CLOB_PRICES_URL,
            params={"market": token_id, "interval": "max"},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Polymarket price history fetch failed for %s: %s", token_id, exc)
        return []

    out = []
    for point in data.get("history", []):
        try:
            ts = datetime.fromtimestamp(int(point["t"]), tz=timezone.utc).replace(tzinfo=None)
            out.append((ts, max(0.0, min(1.0, float(point["p"])))))
        except (KeyError, TypeError, ValueError):
            continue
    return out


# ---------------------------------------------------------------------
# Kalshi
# ---------------------------------------------------------------------


def parse_kalshi_market(raw: dict) -> dict | None:
    """Normalize one Kalshi /markets object. Kalshi prices are integer
    cents (0-100); we convert to a 0-1 probability throughout this app.
    """
    ticker = raw.get("ticker")
    if not ticker:
        return None

    last_price = raw.get("last_price")
    if last_price is None:
        # Fall back to the mid of the yes bid/ask if there's no last trade yet.
        bid, ask = raw.get("yes_bid"), raw.get("yes_ask")
        if bid is None or ask is None:
            return None
        last_price = (bid + ask) / 2

    try:
        yes_prob = float(last_price) / 100.0
    except (TypeError, ValueError):
        return None

    status = (raw.get("status") or "").lower()
    closed = status in ("closed", "settled", "finalized")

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
        "close_time": raw.get("close_time"),
    }


def fetch_kalshi_markets(max_pages: int = 5, limit: int = 100) -> list[dict]:
    """Cursor-paginated /markets listing, parsed and flattened."""
    parsed = []
    cursor = None
    for _ in range(max_pages):
        params = {"limit": limit, "status": "open"}
        if cursor:
            params["cursor"] = cursor
        try:
            resp = httpx.get(f"{KALSHI_BASE_URL}/markets", params=params, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Kalshi markets fetch failed: %s", exc)
            break

        for raw in data.get("markets", []):
            try:
                p = parse_kalshi_market(raw)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Skipping unparseable Kalshi market %r: %s", raw.get("ticker"), exc)
                continue
            if p:
                parsed.append(p)

        cursor = data.get("cursor")
        if not cursor:
            break
    return parsed


def fetch_kalshi_price_history(series_ticker: str, ticker: str) -> list[tuple[datetime, float]]:
    """(timestamp, yes_prob) candlestick closes, oldest first. Tries the
    live candlesticks endpoint first, then the historical one Kalshi uses
    for markets that settled before its historical-data cutover.
    """
    urls = [
        f"{KALSHI_BASE_URL}/series/{series_ticker}/markets/{ticker}/candlesticks",
        f"{KALSHI_BASE_URL}/historical/markets/{ticker}/candlesticks",
    ]
    for url in urls:
        try:
            resp = httpx.get(url, params={"period_interval": 60}, timeout=HTTP_TIMEOUT)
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

    if market is None:
        market = Market(
            source=source,
            external_ref=parsed["external_ref"],
            slug=f"{source}-{slugify(parsed['title'])}-{parsed['external_ref']}"[:120],
            title=parsed["title"],
            description=parsed["description"],
            category=parsed["category"],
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
        try:
            resp = httpx.get(
                POLYMARKET_GAMMA_URL,
                params={"condition_ids": market.external_ref},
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
        history = fetch_kalshi_price_history(series_ticker, market.external_ref)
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
