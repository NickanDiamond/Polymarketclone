"""Backtests the EV engine's HistoricalDriftEstimator against resolved,
ingested markets — the thing that actually matters: does the engine's
probability estimate beat just using the raw market price?

Usage:
    python -m app.backtest [--snapshot-hours 24] [--out BACKTEST_RESULTS.md]

Methodology (see the "Backtest" section of README.md for the full
writeup):
  1. For each resolved market ingested from Polymarket/Kalshi with at
     least MIN_POINTS of recorded ExternalPricePoint history from before
     the snapshot cutoff:
  2. Snapshot time = close_time - `--snapshot-hours` (default 24h), where
     close_time is the real exchange's own reported close/settlement
     timestamp (captured by ingest.py at ingest time) — deliberately NOT
     resolved_at, which only records when *our own scheduler* happened to
     poll and notice the resolution. A market can be ingested long after
     it actually closed (e.g. the first time we ever see it is already in
     Polymarket/Kalshi's closed-markets listing), in which case resolved_at
     could be weeks after the real event; anchoring on it would let the
     "snapshot" include price history from after the real resolution —
     textbook look-ahead bias, just laundered through processing delay
     instead of an obvious off-by-one.
  3. Truncate that market's price history to points at or before the
     snapshot — this is the look-ahead-bias guard: the engine (and the
     "raw market price" baseline) only ever sees data a real bettor
     would have had at that moment, never the resolution itself or any
     price movement after the snapshot.
  4. Run time_weighted_average() on the truncated history to get the
     engine's fair_prob, exactly as the live recommendation engine would.
  5. Score both the engine's fair_prob and the raw market price at the
     snapshot against the real outcome using Brier score (mean squared
     error between a stated probability and the 0/1 outcome — lower is
     better, 0 is a perfect forecast). This is the standard way to grade
     a probabilistic forecaster and it's intentionally symmetric: the
     engine has to actually beat "just use the market price" to look
     good here, not merely produce a confident-sounding number.
  6. Also simulate betting $1 at the snapshot price on whichever side the
     engine's EV math (see ev_engine._ev_per_dollar) preferred, using the
     real resolution to compute realized profit — a second, more
     intuitive way to see whether the edge was real.

Known limitation: this only backtests HistoricalDriftEstimator. The
ExternalOddsEstimator (sportsbook devig) isn't backtested here because
The Odds API's historical-odds endpoint isn't on its free tier, so there's
no way to pull sportsbook lines as they stood in the past without paying
for it. That's a real gap, not swept under the rug — see the README.
"""

import argparse
from datetime import datetime, timedelta
from typing import Optional

from app.database import SessionLocal
from app.models import ExternalPricePoint, Market, MarketStatus, Outcome
from app.services.ev_engine import _ev_per_dollar, time_weighted_average

MIN_POINTS = 3


def brier_score(prob: float, outcome: float) -> float:
    return (prob - outcome) ** 2


def backtest_market(market: Market, snapshot_hours: int) -> Optional[dict]:
    # close_time (not resolved_at!) anchors the snapshot — see the module
    # docstring for why. A market without a close_time we could parse at
    # ingest just isn't eligible for the backtest.
    if market.resolved_outcome is None or market.close_time is None:
        return None

    snapshot_time = market.close_time - timedelta(hours=snapshot_hours)
    points: list[ExternalPricePoint] = [
        p for p in market.external_price_points if p.timestamp <= snapshot_time
    ]
    if len(points) < MIN_POINTS:
        return None

    points.sort(key=lambda p: p.timestamp)
    market_price = points[-1].yes_prob  # last known real price at/before the snapshot
    fair_prob = min(max(time_weighted_average([(p.timestamp, p.yes_prob) for p in points]),
                        0.01), 0.99)

    outcome = 1.0 if market.resolved_outcome == Outcome.YES else 0.0

    engine_brier = brier_score(fair_prob, outcome)
    market_brier = brier_score(market_price, outcome)

    ev_yes = _ev_per_dollar(fair_prob, market_price)
    ev_no = _ev_per_dollar(1 - fair_prob, 1 - market_price)
    side, ev = (Outcome.YES, ev_yes) if ev_yes >= ev_no else (Outcome.NO, ev_no)

    # Simulated $1 stake at the snapshot price, share-style payout (see
    # ev_engine.py's module docstring for why prices behave like share
    # prices here): win pays 1/price, lose pays 0.
    price_paid = market_price if side == Outcome.YES else 1 - market_price
    won = (side == Outcome.YES and outcome == 1.0) or (side == Outcome.NO and outcome == 0.0)
    price_paid = min(max(price_paid, 0.01), 0.99)
    profit = (1 / price_paid - 1) if won else -1.0

    return {
        "market": market,
        "snapshot_time": snapshot_time,
        "n_points": len(points),
        "market_price": market_price,
        "fair_prob": fair_prob,
        "outcome": outcome,
        "engine_brier": engine_brier,
        "market_brier": market_brier,
        "suggested_side": side,
        "expected_value_per_dollar": ev,
        "traded_only_if_positive_ev": ev > 0,
        "profit": profit if ev > 0 else 0.0,  # only "bet" when the engine said to
    }


def run_backtest(snapshot_hours: int = 24) -> list[dict]:
    db = SessionLocal()
    try:
        markets = (
            db.query(Market)
            .filter(Market.status == MarketStatus.RESOLVED, Market.source != "local")
            .all()
        )
        results = []
        for market in markets:
            r = backtest_market(market, snapshot_hours)
            if r:
                results.append(r)
        return results
    finally:
        db.close()


def summarize(results: list[dict], snapshot_hours: int) -> str:
    if not results:
        return (
            "# Backtest results\n\n"
            "No resolved, ingested markets had enough pre-snapshot price history to "
            "backtest yet. This fills in over time as the scheduler ingests and "
            "resolves real Polymarket/Kalshi markets — see README.md's Backtest section "
            "for how to speed this up with `backfill_price_history`.\n"
        )

    n = len(results)
    avg_engine_brier = sum(r["engine_brier"] for r in results) / n
    avg_market_brier = sum(r["market_brier"] for r in results) / n

    traded = [r for r in results if r["traded_only_if_positive_ev"]]
    total_profit = sum(r["profit"] for r in traded)
    roi_pct = (total_profit / len(traded) * 100) if traded else 0.0

    verdict = (
        "beat" if avg_engine_brier < avg_market_brier
        else "did not beat" if avg_engine_brier > avg_market_brier
        else "tied"
    )

    lines = [
        "# Backtest results",
        "",
        f"Snapshot: {snapshot_hours}h before resolution, using only price data from before "
        "that point (no look-ahead).",
        "",
        f"- Markets backtested: **{n}**",
        f"- Engine Brier score (lower is better): **{avg_engine_brier:.4f}**",
        f"- Raw market-price Brier score: **{avg_market_brier:.4f}**",
        f"- The engine **{verdict}** the raw market price as a forecaster.",
        "",
        f"- Markets where the engine said to bet (positive EV): **{len(traded)}** / {n}",
        f"- Simulated return on those bets: **{roi_pct:+.1f}%** per $1 staked "
        f"(total simulated profit: {total_profit:+.2f})",
        "",
        "Limitation: this only covers the offline HistoricalDriftEstimator. "
        "ExternalOddsEstimator (sportsbook devig) isn't backtested — The Odds API's "
        "historical odds endpoint isn't free, so there's no way to pull past sportsbook "
        "lines without a paid plan.",
        "",
        "## Per-market detail",
        "",
        "| Market | Snapshot price | Engine estimate | Outcome | Suggested bet | EV/$ | Profit |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in sorted(results, key=lambda r: r["market"].close_time or datetime.min):
        m = r["market"]
        lines.append(
            f"| {m.title[:60]} | {r['market_price']:.2f} | {r['fair_prob']:.2f} | "
            f"{'YES' if r['outcome'] == 1.0 else 'NO'} | {r['suggested_side'].value} | "
            f"{r['expected_value_per_dollar']:+.2f} | {r['profit']:+.2f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-hours", type=int, default=24)
    parser.add_argument("--out", default="BACKTEST_RESULTS.md")
    args = parser.parse_args()

    results = run_backtest(args.snapshot_hours)
    report = summarize(results, args.snapshot_hours)

    with open(args.out, "w") as f:
        f.write(report)

    print(report)
    print(f"\nWritten to {args.out}")


if __name__ == "__main__":
    main()
