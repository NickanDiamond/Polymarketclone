"""Tests for the pure parse_* functions against hand-built fixtures that
match each exchange's documented response shape — deliberately not
hitting the live APIs (no network in CI, and no guarantee the sandbox
this was built in could even reach them). See ingest.py's module
docstring for the caveat about verifying field names against a real
deploy.
"""

from app.models import Outcome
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
