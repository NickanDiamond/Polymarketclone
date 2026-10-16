from datetime import datetime, timedelta

from app.models import Market, MarketStatus, Outcome, PricePoint
from app.services.ev_engine import HistoricalDriftEstimator, evaluate_market, get_recommendations


_counter = 0


def _market_with_history(db_session, *, yes_pool, no_pool, history_prob=0.5, n_points=10,
                          status=MarketStatus.OPEN):
    global _counter
    _counter += 1
    market = Market(slug=f"test-market-{_counter}", title="Test market", yes_pool=yes_pool,
                     no_pool=no_pool, status=status)
    db_session.add(market)
    db_session.commit()
    db_session.refresh(market)

    start = datetime.utcnow() - timedelta(days=5)
    for i in range(n_points):
        db_session.add(PricePoint(
            market_id=market.id, yes_prob=history_prob,
            timestamp=start + timedelta(hours=i * 6),
        ))
    db_session.commit()
    db_session.refresh(market)
    return market


def test_drift_estimator_needs_minimum_points(db_session):
    market = _market_with_history(db_session, yes_pool=50, no_pool=50, n_points=2)
    estimator = HistoricalDriftEstimator()
    assert estimator.estimate(db_session, market) is None


def test_drift_estimator_flags_whipsawed_price(db_session):
    # Steady history around 0.5, but a big recent bet has pushed the
    # *current* pooled price up to 0.9 — that gap is the signal.
    market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5, n_points=12)
    estimator = HistoricalDriftEstimator()
    result = estimator.estimate(db_session, market)

    assert result is not None
    assert 0.4 < result.fair_prob < 0.6  # pulled toward the steady historical average
    assert result.confidence > 0


def test_evaluate_market_suggests_fading_the_spike(db_session):
    market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5, n_points=12)
    rec = evaluate_market(db_session, market)

    assert rec is not None
    # Price says 90% YES, history says ~50% — the EV bet is NO.
    assert rec["suggested_side"] == Outcome.NO
    assert rec["expected_value_per_dollar"] > 0
    assert rec["edge"] < 0  # fair_prob - market_prob is negative (fair << price)


def test_evaluate_market_returns_none_with_no_edge(db_session):
    # History and current price agree — nothing to recommend.
    market = _market_with_history(db_session, yes_pool=50, no_pool=50, history_prob=0.5, n_points=12)
    assert evaluate_market(db_session, market) is None


def test_get_recommendations_only_includes_open_markets(db_session):
    open_market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5,
                                        n_points=12, status=MarketStatus.OPEN)
    resolved_market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5,
                                            n_points=12, status=MarketStatus.RESOLVED)

    recs = get_recommendations(db_session, limit=10, min_confidence=0.0)
    ids = {r["market_id"] for r in recs}
    assert open_market.id in ids
    assert resolved_market.id not in ids
