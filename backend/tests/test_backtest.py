from datetime import datetime, timedelta

from app.backtest import backtest_market, brier_score, summarize
from app.models import ExternalPricePoint, Market, MarketStatus, Outcome


def _resolved_market(db_session, *, outcome: Outcome, snapshot_price: float,
                      steady_prob: float = 0.5):
    """A resolved, ingested market whose price sat at `steady_prob` for a
    long stretch, then moved to `snapshot_price` right before the 24h
    snapshot cutoff, then (crucially) kept moving *after* the cutoff —
    the post-cutoff points exist specifically to prove the backtest
    ignores them (no look-ahead).
    """
    now = datetime.utcnow()
    market = Market(
        slug="backtest-market", title="Backtest market", source="polymarket",
        external_ref="bt-1", status=MarketStatus.RESOLVED,
        resolved_outcome=outcome, resolved_at=now,
    )
    db_session.add(market)
    db_session.commit()
    db_session.refresh(market)

    # Steady history well before the snapshot (resolved_at - 24h).
    start = now - timedelta(days=5)
    for i in range(10):
        db_session.add(ExternalPricePoint(
            market_id=market.id, yes_prob=steady_prob,
            timestamp=start + timedelta(hours=i * 6),
        ))
    # Right at the snapshot boundary.
    db_session.add(ExternalPricePoint(
        market_id=market.id, yes_prob=snapshot_price,
        timestamp=now - timedelta(hours=24),
    ))
    # AFTER the snapshot — the backtest must not see this.
    db_session.add(ExternalPricePoint(
        market_id=market.id, yes_prob=0.99 if outcome == Outcome.YES else 0.01,
        timestamp=now - timedelta(hours=1),
    ))
    db_session.commit()
    db_session.refresh(market)
    return market


def test_backtest_ignores_points_after_the_snapshot(db_session):
    market = _resolved_market(db_session, outcome=Outcome.YES, snapshot_price=0.3)
    result = backtest_market(market, snapshot_hours=24)

    assert result is not None
    # If the post-snapshot 0.99 point leaked in, market_price would be 0.99.
    assert result["market_price"] == 0.3


def test_backtest_engine_beats_market_when_history_pulls_toward_truth(db_session):
    # Steady history at 0.5, but the price right at the snapshot spiked to
    # 0.3 — the engine's time-weighted average should sit closer to 0.5
    # than the raw snapshot price does, and since the real outcome is
    # YES, that means a lower (better) Brier score for the engine.
    market = _resolved_market(db_session, outcome=Outcome.YES, snapshot_price=0.3,
                               steady_prob=0.5)
    result = backtest_market(market, snapshot_hours=24)

    assert result is not None
    assert result["fair_prob"] > result["market_price"]  # pulled back up toward 0.5+
    assert result["engine_brier"] < result["market_brier"]
    assert result["suggested_side"] == Outcome.YES  # fair_prob > price -> YES has edge
    assert result["expected_value_per_dollar"] > 0
    assert result["profit"] > 0  # it bet YES and YES won


def test_backtest_returns_none_with_insufficient_history(db_session):
    now = datetime.utcnow()
    market = Market(slug="thin-market", title="Thin", source="kalshi", external_ref="thin-1",
                     status=MarketStatus.RESOLVED, resolved_outcome=Outcome.YES, resolved_at=now)
    db_session.add(market)
    db_session.commit()
    db_session.refresh(market)
    # Only one point, and it's before the snapshot — still below MIN_POINTS.
    db_session.add(ExternalPricePoint(market_id=market.id, yes_prob=0.5,
                                       timestamp=now - timedelta(hours=30)))
    db_session.commit()
    db_session.refresh(market)

    assert backtest_market(market, snapshot_hours=24) is None


def test_backtest_skips_unresolved_markets(db_session):
    market = Market(slug="open-market", title="Still open", source="polymarket",
                     external_ref="open-1")
    db_session.add(market)
    db_session.commit()
    assert backtest_market(market, snapshot_hours=24) is None


def test_brier_score_perfect_forecast_is_zero():
    assert brier_score(1.0, 1.0) == 0.0
    assert brier_score(0.0, 0.0) == 0.0


def test_brier_score_confidently_wrong_is_worst_case():
    assert brier_score(1.0, 0.0) == 1.0


def test_summarize_handles_empty_results():
    report = summarize([], snapshot_hours=24)
    assert "No resolved" in report


def test_summarize_reports_verdict(db_session):
    market = _resolved_market(db_session, outcome=Outcome.YES, snapshot_price=0.3)
    result = backtest_market(market, snapshot_hours=24)
    report = summarize([result], snapshot_hours=24)
    assert "beat the raw market price" in report or "**beat**" in report
