"""Tests for the pure parse_* functions against hand-built fixtures that
match each exchange's documented response shape — deliberately not
hitting the live APIs (no network in CI, and no guarantee the sandbox
this was built in could even reach them). See ingest.py's module
docstring for the caveat about verifying field names against a real
deploy.

Also covers fetch_polymarket_markets / fetch_kalshi_markets' pagination
logic with monkeypatched httpx.get, since that's plain control flow we
can verify without the network.
"""

from datetime import datetime, timezone

from app.models import Market, MarketStatus, Outcome
from app.services import ingest
from app.services.ingest import parse_kalshi_market, parse_polymarket_market

# ---------------------------------------------------------------------
# Polymarket
# ---------------------------------------------------------------------


def test_parse_polymarket_market_basic():
    raw = {
        "id": "12345",
        "conditionId": "0xabc123",
        "question": "Will the Fed cut rates in March?",
        "description": "Resolves YES if...",
        "category": "Politics",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.62", "0.38"]',
        "clobTokenIds": '["111", "222"]',
        "closed": False,
        "endDate": "2027-03-20T00:00:00Z",
    }
    parsed = parse_polymarket_market(raw)

    assert parsed is not None
    assert parsed["external_ref"] == "0xabc123"
    assert parsed["yes_token_id"] == "111"
    assert parsed["title"] == "Will the Fed cut rates in March?"
    assert parsed["category"] == "politics"
    assert abs(parsed["yes_prob"] - 0.62) < 1e-9
    assert parsed["closed"] is False
    assert parsed["resolved_outcome"] is None


def test_parse_polymarket_market_handles_native_lists():
    # Not every client/version JSON-encodes these as strings — accept
    # native lists too.
    raw = {
        "conditionId": "0xdef",
        "question": "Q",
        "outcomes": ["Yes", "No"],
        "outcomePrices": [0.3, 0.7],
        "clobTokenIds": ["a", "b"],
        "closed": False,
    }
    parsed = parse_polymarket_market(raw)
    assert parsed is not None
    assert abs(parsed["yes_prob"] - 0.3) < 1e-9


def test_parse_polymarket_market_closed_resolves_yes():
    raw = {
        "conditionId": "0xabc",
        "question": "Resolved market",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["1", "0"]',
        "clobTokenIds": '["1", "2"]',
        "closed": True,
    }
    parsed = parse_polymarket_market(raw)
    assert parsed["closed"] is True
    assert parsed["resolved_outcome"] == Outcome.YES


def test_parse_polymarket_market_closed_resolves_no():
    raw = {
        "conditionId": "0xabc",
        "question": "Resolved market",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0", "1"]',
        "clobTokenIds": '["1", "2"]',
        "closed": True,
    }
    parsed = parse_polymarket_market(raw)
    assert parsed["resolved_outcome"] == Outcome.NO


def test_parse_polymarket_market_skips_non_binary():
    raw = {
        "conditionId": "0xabc",
        "question": "Multi-outcome market",
        "outcomes": '["A", "B", "C"]',
        "outcomePrices": '["0.3", "0.3", "0.4"]',
        "closed": False,
    }
    assert parse_polymarket_market(raw) is None


def test_parse_polymarket_market_skips_two_outcome_non_yes_no():
    # Exactly two outcomes, but not actually a Yes/No framing (e.g. a
    # two-team matchup) — must not be silently mislabeled by assuming
    # position 0 is "YES".
    raw = {
        "conditionId": "0xteam",
        "question": "Team A vs. Team B",
        "outcomes": '["Team A", "Team B"]',
        "outcomePrices": '["0.55", "0.45"]',
        "clobTokenIds": '["1", "2"]',
        "closed": False,
    }
    assert parse_polymarket_market(raw) is None


def test_parse_polymarket_market_closed_ambiguous_price_leaves_unresolved():
    # Closed-for-trading is not the same as settled — a price that hasn't
    # clearly converged to 0 or 1 shouldn't be guessed as a resolution.
    raw = {
        "conditionId": "0xabc",
        "question": "Closed but not yet settled",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.6", "0.4"]',
        "clobTokenIds": '["1", "2"]',
        "closed": True,
    }
    parsed = parse_polymarket_market(raw)
    assert parsed["closed"] is True
    assert parsed["resolved_outcome"] is None


def test_parse_timestamp_handles_short_utc_offset_from_live_polymarket():
    # A live call showed Polymarket's closedTime field actually comes back
    # as e.g. "2026-04-21 21:06:26+00" — a space separator and a 2-digit
    # UTC offset with no minutes. datetime.fromisoformat() only accepts
    # that loose a format starting in Python 3.11; on 3.9 (confirmed to be
    # what a real deploy of this app runs) it raised ValueError and this
    # silently returned None for every market, so close_time was null for
    # every ingested market and the backtest never had anything eligible.
    parsed = ingest._parse_timestamp("2026-04-21 21:06:26+00")
    assert parsed == datetime(2026, 4, 21, 21, 6, 26)


def test_parse_timestamp_still_handles_z_suffix():
    assert ingest._parse_timestamp("2026-04-21T19:00:00Z") == datetime(2026, 4, 21, 19, 0, 0)


def test_parse_polymarket_market_prefers_closed_time_over_end_date():
    raw = {
        "conditionId": "0xabc",
        "question": "Q",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.5", "0.5"]',
        "endDate": "2027-01-01T00:00:00Z",
        "closedTime": "2026-06-15T12:00:00Z",
    }
    parsed = parse_polymarket_market(raw)
    assert parsed["close_time"] == "2026-06-15T12:00:00Z"


def test_parse_polymarket_market_skips_missing_condition_id():
    raw = {
        "question": "No id",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.5", "0.5"]',
    }
    assert parse_polymarket_market(raw) is None


def test_parse_polymarket_market_skips_malformed_prices():
    raw = {
        "conditionId": "0xabc",
        "question": "Bad prices",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": "not json",
    }
    assert parse_polymarket_market(raw) is None


# ---------------------------------------------------------------------
# Kalshi
# ---------------------------------------------------------------------


def test_parse_kalshi_market_basic():
    raw = {
        "ticker": "FED-25MAR-T",
        "series_ticker": "FED-25MAR",
        "title": "Fed cuts rates in March",
        "last_price": 65,
        "status": "active",
        "category": "Economics",
    }
    parsed = parse_kalshi_market(raw)

    assert parsed is not None
    assert parsed["external_ref"] == "FED-25MAR-T"
    assert parsed["series_ticker"] == "FED-25MAR"
    assert abs(parsed["yes_prob"] - 0.65) < 1e-9
    assert parsed["closed"] is False


def test_parse_kalshi_market_falls_back_to_bid_ask_mid():
    raw = {"ticker": "ABC", "yes_bid": 40, "yes_ask": 60, "status": "active"}
    parsed = parse_kalshi_market(raw)
    assert parsed is not None
    assert abs(parsed["yes_prob"] - 0.5) < 1e-9


def test_parse_kalshi_market_settled_resolves_outcome():
    raw = {"ticker": "ABC", "last_price": 100, "status": "settled", "result": "yes"}
    parsed = parse_kalshi_market(raw)
    assert parsed["closed"] is True
    assert parsed["resolved_outcome"] == Outcome.YES


def test_parse_kalshi_market_settled_no_result_leaves_outcome_unresolved():
    raw = {"ticker": "ABC", "last_price": 50, "status": "settled", "result": ""}
    parsed = parse_kalshi_market(raw)
    assert parsed["closed"] is True
    assert parsed["resolved_outcome"] is None


def test_parse_kalshi_market_skips_missing_ticker():
    assert parse_kalshi_market({"last_price": 50}) is None


def test_parse_kalshi_market_skips_missing_price():
    assert parse_kalshi_market({"ticker": "ABC"}) is None


def test_parse_kalshi_market_skips_multivariate_combo():
    # Confirmed live: Kalshi's "open" listing is currently dominated by
    # these bundled-leg combo markets, flagged by mve_collection_ticker.
    raw = {
        "ticker": "KXMVECROSSCATEGORY-S2026ABC",
        "mve_collection_ticker": "KXMVECROSSCATEGORY-S2026ABC",
        "title": "yes Indiana,yes Brandon Ingram: 15+,yes Julius Randle: 15+",
        "last_price_dollars": "0.0000",
        "status": "active",
    }
    assert parse_kalshi_market(raw) is None


def test_parse_kalshi_market_uses_last_price_dollars_not_cents():
    # Confirmed live: last_price/yes_bid/yes_ask came back null on every
    # sampled market — only the _dollars fields were actually populated,
    # and they're already on a 0-1 scale (not 0-100 cents).
    raw = {
        "ticker": "KXNBARACE-26DEC16PHXDET-10-PHX",
        "title": "Phoenix reaches 10 points first",
        "status": "determined",
        "result": "no",
        "last_price": None,
        "last_price_dollars": "0.0100",
        "yes_bid": None,
        "yes_ask": None,
        "yes_bid_dollars": "0.0000",
        "yes_ask_dollars": "1.0000",
    }
    parsed = parse_kalshi_market(raw)
    assert parsed is not None
    assert abs(parsed["yes_prob"] - 0.01) < 1e-9
    # "determined" is Kalshi's real status value for a closed market —
    # the old code's closed-check didn't recognize it at all.
    assert parsed["closed"] is True
    assert parsed["resolved_outcome"] == Outcome.NO


def test_parse_kalshi_market_ignores_degenerate_bid_ask_on_closed_market():
    # A closed market with no live order book defaults yes_bid/ask_dollars
    # to the degenerate (0.0, 1.0) pair — that's not a real midpoint, and
    # last_price_dollars (the actual last trade) should win instead.
    raw = {
        "ticker": "ABC",
        "status": "finalized",
        "result": "yes",
        "last_price_dollars": "0.9900",
        "yes_bid_dollars": "0.0000",
        "yes_ask_dollars": "1.0000",
    }
    parsed = parse_kalshi_market(raw)
    assert parsed is not None
    assert abs(parsed["yes_prob"] - 0.99) < 1e-9


def test_parse_kalshi_market_open_zero_price_falls_back_to_bid_ask_dollars():
    # An open market with no trade yet often reports last_price_dollars
    # as "0.0000", which is a "no data yet" placeholder, not a confirmed
    # 0% probability — prefer a real bid/ask midpoint when there is one.
    raw = {
        "ticker": "ABC",
        "status": "active",
        "last_price_dollars": "0.0000",
        "yes_bid_dollars": "0.4000",
        "yes_ask_dollars": "0.6000",
    }
    parsed = parse_kalshi_market(raw)
    assert parsed is not None
    assert abs(parsed["yes_prob"] - 0.5) < 1e-9


# ---------------------------------------------------------------------
# Fetch pagination (httpx.get monkeypatched — no network)
# ---------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def test_fetch_polymarket_markets_paginates_until_short_page(monkeypatch):
    calls = []

    def _binary(ref):
        return {
            "conditionId": ref, "question": ref,
            "outcomes": '["Yes", "No"]', "outcomePrices": '["0.5", "0.5"]',
            "clobTokenIds": '["1", "2"]',
        }

    pages = {
        0: [_binary("a"), _binary("b")],
        2: [_binary("c")],  # short page — this is the last one
    }

    def fake_get(url, params=None, timeout=None):
        calls.append(dict(params))
        return _FakeResponse(pages.get(params["offset"], []))

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    markets = ingest.fetch_polymarket_markets(limit=2, max_pages=5)

    assert [m["external_ref"] for m in markets] == ["a", "b", "c"]
    assert len(calls) == 2  # stopped after the short page, never asked for offset=4
    assert calls[0]["order"] == "volume"


def test_fetch_polymarket_markets_stops_at_max_pages(monkeypatch):
    def _binary(ref):
        return {
            "conditionId": ref, "question": ref,
            "outcomes": '["Yes", "No"]', "outcomePrices": '["0.5", "0.5"]',
        }

    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(params["offset"])
        # Always a full page — would paginate forever without max_pages.
        return _FakeResponse([_binary(f"m{params['offset']}")])

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    markets = ingest.fetch_polymarket_markets(limit=1, max_pages=3)

    assert len(markets) == 3
    assert calls == [0, 1, 2]


def test_fetch_polymarket_price_history_parses_data_api_shape(monkeypatch):
    # The old CLOB endpoint's {"history": [{"t": ..., "p": ...}]} shape is
    # retired — confirmed live, it now 410s. This is the real Data API
    # shape that replaced it.
    def fake_get(url, params=None, timeout=None):
        assert url == ingest.POLYMARKET_PRICES_HISTORY_URL
        assert params["token_id"] == "tok-1"
        assert params["interval"] == "max"
        return _FakeResponse({
            "data": [
                {"timestamp": 1000, "price": 0.4, "resolution_seconds": 3600},
                {"timestamp": 2000, "price": 0.5, "resolution_seconds": 3600},
            ],
            "pagination": {"has_more": False, "next_cursor": None},
        })

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    history = ingest.fetch_polymarket_price_history("tok-1")

    assert len(history) == 2
    assert history[0][0] == datetime.fromtimestamp(1000, tz=timezone.utc).replace(tzinfo=None)
    assert abs(history[0][1] - 0.4) < 1e-9
    assert abs(history[1][1] - 0.5) < 1e-9


def test_fetch_polymarket_price_history_follows_cursor_pagination(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(params.get("cursor"))
        if params.get("cursor") is None:
            return _FakeResponse({
                "data": [{"timestamp": 1000, "price": 0.4, "resolution_seconds": 3600}],
                "pagination": {"has_more": True, "next_cursor": "page2"},
            })
        return _FakeResponse({
            "data": [{"timestamp": 2000, "price": 0.6, "resolution_seconds": 3600}],
            "pagination": {"has_more": False, "next_cursor": None},
        })

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    history = ingest.fetch_polymarket_price_history("tok-1")

    assert calls == [None, "page2"]
    assert len(history) == 2


def test_fetch_kalshi_markets_scans_open_closed_and_settled(monkeypatch):
    seen_statuses = []

    by_status = {
        "open": {"markets": [{"ticker": "OPEN-1", "last_price": 50, "status": "active"}]},
        "closed": {"markets": [{"ticker": "CLOSED-1", "last_price": 80, "status": "closed"}]},
        "settled": {"markets": [{"ticker": "SETTLED-1", "last_price": 100,
                                  "status": "settled", "result": "yes"}]},
    }

    def fake_get(url, params=None, timeout=None):
        seen_statuses.append(params["status"])
        return _FakeResponse(by_status.get(params["status"], {"markets": []}))

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    markets = ingest.fetch_kalshi_markets()

    assert {"open", "closed", "settled"}.issubset(set(seen_statuses))
    tickers = {m["external_ref"] for m in markets}
    assert tickers == {"OPEN-1", "CLOSED-1", "SETTLED-1"}


# ---------------------------------------------------------------------
# _upsert_market actually persists close_time
# ---------------------------------------------------------------------


def test_upsert_market_stores_close_time_on_create(db_session):
    parsed = {
        "external_ref": "0xclose", "title": "T", "description": "", "category": "general",
        "yes_prob": 0.5, "closed": False, "resolved_outcome": None,
        "close_time": "2026-06-15T12:00:00Z",
    }
    market = ingest._upsert_market(db_session, "polymarket", parsed)
    assert market.close_time == datetime(2026, 6, 15, 12, 0, 0)


def test_upsert_market_refreshes_close_time_on_update(db_session):
    first = {
        "external_ref": "0xupdate", "title": "T", "description": "", "category": "general",
        "yes_prob": 0.5, "closed": False, "resolved_outcome": None,
        "close_time": "2026-06-15T12:00:00Z",
    }
    ingest._upsert_market(db_session, "polymarket", first)
    db_session.commit()

    second = dict(first, close_time="2026-07-01T00:00:00Z")
    market = ingest._upsert_market(db_session, "polymarket", second)
    assert market.close_time == datetime(2026, 7, 1, 0, 0, 0)


# ---------------------------------------------------------------------
# Price-history backfill (live call found both of these broken: Kalshi's
# candlesticks endpoint 400s without start_ts/end_ts, and Gamma returns
# zero matches for a resolved market's condition_ids without closed=true)
# ---------------------------------------------------------------------


def test_fetch_kalshi_price_history_sends_required_start_end_ts(monkeypatch):
    seen_params = {}

    def fake_get(url, params=None, timeout=None):
        seen_params.update(params)
        return _FakeResponse({"candlesticks": []})

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    ingest.fetch_kalshi_price_history("SERIES", "SERIES-TICKER")

    # No window given — must still send a start_ts/end_ts pair rather than
    # omitting them (a live call showed the endpoint 400s otherwise).
    assert "start_ts" in seen_params
    assert "end_ts" in seen_params
    assert seen_params["start_ts"] < seen_params["end_ts"]


def test_fetch_kalshi_price_history_uses_given_window(monkeypatch):
    seen_params = {}

    def fake_get(url, params=None, timeout=None):
        seen_params.update(params)
        return _FakeResponse({"candlesticks": []})

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    ingest.fetch_kalshi_price_history("SERIES", "SERIES-TICKER", start_ts=1000, end_ts=2000)

    assert seen_params["start_ts"] == 1000
    assert seen_params["end_ts"] == 2000


def test_backfill_price_history_polymarket_requests_closed_true(monkeypatch, db_session):
    market = Market(
        slug="pm-backfill", title="T", source="polymarket",
        external_ref="0xabc", close_time=datetime(2026, 6, 1),
        status=MarketStatus.RESOLVED,
    )
    db_session.add(market)
    db_session.commit()

    seen_params = {}

    def fake_get(url, params=None, timeout=None):
        if url == ingest.POLYMARKET_GAMMA_URL:
            seen_params.update(params)
            return _FakeResponse([])  # empty is fine — we only care what was asked for
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    added = ingest.backfill_price_history(db_session, market)

    assert added == 0  # no matches returned, nothing to add
    assert seen_params.get("condition_ids") == "0xabc"
    # A live call showed Gamma returns zero matches for an already-closed
    # market's condition_ids unless closed=true is requested explicitly.
    assert seen_params.get("closed") == "true"


def test_backfill_price_history_kalshi_uses_close_time_window(monkeypatch, db_session):
    close_time = datetime(2026, 6, 15, 12, 0, 0)
    market = Market(
        slug="kalshi-backfill", title="T", source="kalshi",
        external_ref="SERIES-TICKER-X", close_time=close_time,
        status=MarketStatus.RESOLVED,
    )
    db_session.add(market)
    db_session.commit()

    seen_params = {}

    def fake_get(url, params=None, timeout=None):
        seen_params.update(params)
        return _FakeResponse({"candlesticks": []})

    monkeypatch.setattr(ingest.httpx, "get", fake_get)
    ingest.backfill_price_history(db_session, market)

    expected_end = int(close_time.replace(tzinfo=timezone.utc).timestamp())
    assert seen_params.get("end_ts") == expected_end
    assert seen_params.get("start_ts") == expected_end - 60 * 86400
