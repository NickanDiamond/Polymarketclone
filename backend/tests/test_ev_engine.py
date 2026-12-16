from datetime import datetime, timedelta

from app.models import ExternalPricePoint, Market, MarketStatus, Outcome, PricePoint
from app.services.ev_engine import (
    HistoricalDriftEstimator,
    evaluate_market,
    get_recommendations,
    time_weighted_average,
)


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


def test_time_weighted_average_weights_longer_holding_periods_more():
    now = datetime.utcnow()
    # Held at 0.2 for 23 of 24 hours, then 0.9 for the last hour — the
    # average should sit close to 0.2, not a naive 0.55 midpoint.
    points = [(now, 0.2), (now + timedelta(hours=23), 0.9)]
    avg = time_weighted_average(points)
    assert avg < 0.3


def test_time_weighted_average_rejects_empty_input():
    try:
        time_weighted_average([])
        assert False, "expected ValueError"
    except ValueError:
        pass


def _market_with_external_history(db_session, *, yes_pool, no_pool, history_prob=0.5,
                                   n_points=10, source="polymarket"):
    global _counter
    _counter += 1
    market = Market(slug=f"ext-market-{_counter}", title="External test market",
                     source=source, external_ref=f"ref-{_counter}",
                     yes_pool=yes_pool, no_pool=no_pool)
    db_session.add(market)
    db_session.commit()
    db_session.refresh(market)

    start = datetime.utcnow() - timedelta(days=5)
    for i in range(n_points):
        db_session.add(ExternalPricePoint(
            market_id=market.id, yes_prob=history_prob,
            timestamp=start + timedelta(hours=i * 6),
        ))
    db_session.commit()
    db_session.refresh(market)
    return market


def test_drift_estimator_uses_external_history_for_ingested_markets(db_session):
    # No local bets at all (so PricePoint is empty), but plenty of real
    # exchange history showing a steady 0.5 while our seeded pool implies 0.9.
    market = _market_with_external_history(db_session, yes_pool=900, no_pool=100,
                                            history_prob=0.5, n_points=12)
    estimator = HistoricalDriftEstimator()
    result = estimator.estimate(db_session, market)

    assert result is not None
    assert 0.4 < result.fair_prob < 0.6
    assert "real market" in result.rationale


def test_drift_estimator_falls_back_to_local_history_when_external_is_thin(db_session):
    # Only just ingested (1-2 external points) but plenty of local bet
    # history — should fall back to PricePoint instead of returning None.
    market = _market_with_external_history(db_session, yes_pool=900, no_pool=100,
                                            history_prob=0.9, n_points=1, source="kalshi")
    for i in range(12):
        db_session.add(PricePoint(
            market_id=market.id, yes_prob=0.5,
            timestamp=datetime.utcnow() - timedelta(days=5) + timedelta(hours=i * 6),
        ))
    db_session.commit()

    estimator = HistoricalDriftEstimator()
    result = estimator.estimate(db_session, market)
    assert result is not None
    assert 0.4 < result.fair_prob < 0.6
    assert "this pool's" in result.rationale


def test_evaluate_market_uses_latest_external_price_not_stale_pool(db_session):
    # Pool was seeded at ingest when the real price was 0.5 (yes_pool=
    # no_pool=500), but the real market has since moved to, and sat
    # steadily at, 0.8. Comparing against the frozen pool price (0.5)
    # would flag a huge "edge" that's really just time passing; comparing
    # against the latest real price (0.8) correctly finds no edge, since
    # that IS what the steady history says too.
    global _counter
    _counter += 1
    market = Market(slug=f"stale-pool-{_counter}", title="Stale pool market",
                     source="polymarket", external_ref=f"stale-{_counter}",
                     yes_pool=500, no_pool=500)
    db_session.add(market)
    db_session.commit()
    db_session.refresh(market)

    start = datetime.utcnow() - timedelta(days=5)
    for i in range(12):
        db_session.add(ExternalPricePoint(
            market_id=market.id, yes_prob=0.8,
            timestamp=start + timedelta(hours=i * 6),
        ))
    db_session.commit()
    db_session.refresh(market)

    # No real edge: the steady history and the latest real price agree
    # (both ~0.8), so there's nothing to recommend — up to floating-point
    # noise from the time-weighted average, which can round to a
    # razor-thin non-zero EV without being a real signal.
    rec = evaluate_market(db_session, market)
    if rec is not None:
        assert abs(rec["expected_value_per_dollar"]) < 1e-6
        assert abs(rec["edge"]) < 1e-6


def test_drift_estimator_external_confidence_ignores_pool_depth(db_session):
    # Even with a large synthetic pool, confidence for an ingested market
    # should come from sample size alone, not be maxed out by pool depth.
    market = _market_with_external_history(db_session, yes_pool=10_000, no_pool=10_000,
                                            history_prob=0.5, n_points=4)
    estimator = HistoricalDriftEstimator()
    result = estimator.estimate(db_session, market)
    assert result is not None
    # 4/20 = 0.2 sample confidence; would be far higher (up to 1.0) if
    # pool depth (10,000) were blended in like it is for local markets.
    assert result.confidence == 0.2


def test_get_recommendations_only_includes_open_markets(db_session):
    open_market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5,
                                        n_points=12, status=MarketStatus.OPEN)
    resolved_market = _market_with_history(db_session, yes_pool=900, no_pool=100, history_prob=0.5,
                                            n_points=12, status=MarketStatus.RESOLVED)

    recs = get_recommendations(db_session, limit=10, min_confidence=0.0)
    ids = {r["market_id"] for r in recs}
    assert open_market.id in ids
    assert resolved_market.id not in ids
