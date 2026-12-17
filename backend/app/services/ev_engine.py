"""The 'good bets' engine.

This is the piece that turns the app from a Polymarket/Kalshi *clone*
into something with a real algorithmic component: for every open
market it estimates a "fair" probability independent of the market's
current pooled price, and flags markets where the two disagree enough
to be a positive expected-value bet.

Design: a small strategy pattern (`FairValueEstimator` subclasses) so
new signals can be dropped in without touching the ranking/EV math.
Two estimators ship:

  * HistoricalDriftEstimator (always on, no external dependencies) —
    treats the market's own time-weighted average price as a noisy
    estimate of "true" probability, and looks for markets where a thin
    order book let the *current* price drift away from that average.
    This is a real, explainable mean-reversion-in-illiquid-markets
    idea, not a toy.

  * ExternalOddsEstimator (optional, needs ODDS_API_KEY) — for markets
    tagged with `external_ref`, pulls sportsbook odds from a live odds
    API, devigs the two-way line to back out a fair probability, and
    compares that to our pooled price. This is the closest thing to
    what a real prop-trading "mispricing" scanner does.

EV math: prices in this app behave like Polymarket/Kalshi share
prices — a YES share costs `p` and pays $1 if YES happens. So the
expected value of staking $1 on YES, given a fair probability `f`, is

    EV_per_dollar(YES) = f / p - 1
    EV_per_dollar(NO)  = (1 - f) / (1 - p) - 1

which is the standard formula analysts use to size positions on these
platforms. (Actual settlement in this app is pari-mutuel — see
market_service.resolve_market — so realized payout can differ slightly
from this share-price approximation once more money enters the pool
before resolution; the docstring there explains why.)
"""

from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

import httpx

from app.config import settings
from app.models import ExternalPricePoint, Market, MarketStatus, Outcome, PricePoint


@dataclass
class Estimate:
    fair_prob: float
    confidence: float  # 0..1, how much weight to give this estimate
    estimator: str
    rationale: str


class FairValueEstimator:
    name = "base"

    def applies_to(self, market: Market) -> bool:
        return True

    def estimate(self, db: Session, market: Market) -> Optional[Estimate]:
        raise NotImplementedError


def time_weighted_average(timestamped_probs: list[tuple]) -> float:
    """Time-weight a (timestamp, yes_prob) series by how long each value
    held before the next one replaced it (the last point is weighted up
    to the series' own final timestamp, i.e. a point with no successor
    contributes a minimal weight — callers that want it weighted "up to
    now" should append a synthetic trailing point first).

    Pulled out as a standalone, DB-free function so both the live
    HistoricalDriftEstimator and the backtest script (which must only see
    points up to a snapshot time, never the live `market.price_points`
    relationship) share one implementation.
    """
    if not timestamped_probs:
        raise ValueError("time_weighted_average requires at least one point")

    ordered = sorted(timestamped_probs, key=lambda tp: tp[0])
    weighted_sum = 0.0
    weight_total = 0.0
    for i, (ts, prob) in enumerate(ordered):
        if i + 1 < len(ordered):
            weight = max((ordered[i + 1][0] - ts).total_seconds(), 1.0)
        else:
            weight = 1.0
        weighted_sum += prob * weight
        weight_total += weight

    return weighted_sum / weight_total if weight_total > 0 else ordered[-1][1]


def current_price(market: Market) -> float:
    """The price actually being evaluated against for EV/edge purposes.

    For an ingested market, this is the real exchange's own latest
    reported quote (ExternalPricePoint) — our local pool is only ever
    *seeded* once at ingest time and, absent local betting, never moves
    again (see Market.source docstring), so comparing against
    `implied_yes_prob` would just be comparing real price history
    against "whatever the price happened to be on ingest day," flagging
    every ingested market as mispriced purely because time passed. Falls
    back to the pooled price for local markets, and for an ingested
    market with no recorded external quote yet.
    """
    if market.source != "local" and market.external_price_points:
        return market.external_price_points[-1].yes_prob
    return market.implied_yes_prob


class HistoricalDriftEstimator(FairValueEstimator):
    """Time-weighted average price vs. current price, in thin markets.

    For an ingested market (source="polymarket"/"kalshi"), "past prices"
    means the *real* exchange's own price history (ExternalPricePoint) —
    comparing our own bet-driven PricePoint history wouldn't be
    meaningful if few or no local users have bet on it yet. For a local
    demo market, it falls back to PricePoint exactly as before.
    """

    name = "historical_drift"
    MIN_POINTS = 3

    def applies_to(self, market: Market) -> bool:
        return True

    def estimate(self, db: Session, market: Market) -> Optional[Estimate]:
        using_external = market.source != "local"
        points = list(market.external_price_points) if using_external else list(market.price_points)

        if using_external and len(points) < self.MIN_POINTS:
            # Not enough real-exchange history yet (just ingested) — fall
            # back to our own pooled-bet history rather than giving up.
            points = list(market.price_points)
            using_external = False

        if len(points) < self.MIN_POINTS:
            return None

        fair_prob = time_weighted_average([(p.timestamp, p.yes_prob) for p in points])
        fair_prob = min(max(fair_prob, 0.01), 0.99)

        price = current_price(market)
        sample_conf = min(1.0, len(points) / 20)
        if using_external:
            # Pool depth is a synthetic seed for an ingested market (see
            # Market.source docstring) — it reflects nothing about the
            # real market's actual liquidity, so letting it blend into
            # confidence just makes every ingested market look maximally
            # confident. Lean on sample size (how much real exchange
            # history we've actually collected) instead.
            confidence = round(sample_conf, 3)
        else:
            # For a local, bet-driven market, pool depth really is real
            # money, so it's a meaningful confidence signal: a price move
            # backed by real stake is more likely "correct" than a swing
            # on a market with barely any action.
            depth_conf = min(1.0, market.total_pool / 500)
            confidence = round(0.5 * sample_conf + 0.5 * depth_conf, 3)

        drift = fair_prob - price
        source_label = "the real market's" if using_external else "this pool's"
        rationale = (
            f"Time-weighted average of {source_label} price ({fair_prob:.2f}) differs from "
            f"the current price ({price:.2f}) by {abs(drift):.2f}, based on "
            f"{len(points)} price snapshots"
            + (f" and ${market.total_pool:.0f} of pooled stake." if not using_external else ".")
        )
        return Estimate(fair_prob=fair_prob, confidence=confidence, estimator=self.name,
                         rationale=rationale)


class ExternalOddsEstimator(FairValueEstimator):
    """Devigged sportsbook odds for markets tagged with external_ref.

    Expects `external_ref` to be an event id understood by the
    configured odds provider (The Odds API's `id` field). Silently
    no-ops if ODDS_API_KEY isn't set or the request fails, so the app
    runs fine offline / without a paid key.
    """

    name = "external_odds"

    def applies_to(self, market: Market) -> bool:
        return bool(market.external_ref) and bool(settings.odds_api_key)

    def estimate(self, db: Session, market: Market) -> Optional[Estimate]:
        if not self.applies_to(market):
            return None
        try:
            resp = httpx.get(
                f"https://api.the-odds-api.com/v4/sports/upcoming/odds",
                params={
                    "apiKey": settings.odds_api_key,
                    "regions": "us",
                    "markets": "h2h",
                    "eventIds": market.external_ref,
                },
                timeout=5.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            return None

        if not data:
            return None

        # Average the devigged implied probability across all books that
        # quoted this event, for a sturdier consensus estimate.
        implied_probs = []
        for event in data:
            for book in event.get("bookmakers", []):
                for market_odds in book.get("markets", []):
                    outcomes = market_odds.get("outcomes", [])
                    if len(outcomes) != 2:
                        continue
                    prices = [o["price"] for o in outcomes]  # decimal odds
                    raw_probs = [1 / p for p in prices]
                    total = sum(raw_probs)
                    if total <= 0:
                        continue
                    # devig: normalize so both sides sum to 1
                    implied_probs.append(raw_probs[0] / total)

        if not implied_probs:
            return None

        fair_prob = sum(implied_probs) / len(implied_probs)
        confidence = min(1.0, len(implied_probs) / 5)  # more books quoting = more confidence
        rationale = (
            f"Devigged consensus from {len(implied_probs)} sportsbook quote(s) puts fair "
            f"probability at {fair_prob:.2f}, vs. this market's current price of "
            f"{current_price(market):.2f}."
        )
        return Estimate(fair_prob=fair_prob, confidence=confidence, estimator=self.name,
                         rationale=rationale)


ESTIMATORS: list[FairValueEstimator] = [ExternalOddsEstimator(), HistoricalDriftEstimator()]


def _ev_per_dollar(fair_prob: float, price: float) -> float:
    price = min(max(price, 0.001), 0.999)
    return fair_prob / price - 1


def evaluate_market(db: Session, market: Market) -> Optional[dict]:
    """Run every applicable estimator on `market`, keep the most confident
    result, and turn it into a ranked recommendation dict (or None if no
    estimator produced a usable signal, or the edge is negative).
    """
    best: Optional[Estimate] = None
    for estimator in ESTIMATORS:
        if not estimator.applies_to(market):
            continue
        result = estimator.estimate(db, market)
        if result and (best is None or result.confidence > best.confidence):
            best = result

    if best is None:
        return None

    price = current_price(market)
    ev_yes = _ev_per_dollar(best.fair_prob, price)
    ev_no = _ev_per_dollar(1 - best.fair_prob, 1 - price)

    if ev_yes >= ev_no:
        side, ev = Outcome.YES, ev_yes
    else:
        side, ev = Outcome.NO, ev_no

    if ev <= 0:
        return None  # no positive-EV side; not a "good bet"

    return {
        "market_id": market.id,
        "slug": market.slug,
        "title": market.title,
        "market_prob": round(price, 4),
        "fair_prob": round(best.fair_prob, 4),
        "edge": round(best.fair_prob - price, 4),
        "suggested_side": side,
        "expected_value_per_dollar": round(ev, 4),
        "confidence": best.confidence,
        "estimator": best.estimator,
        "rationale": best.rationale,
    }


def get_recommendations(db: Session, limit: int = 10, min_confidence: float = 0.2) -> list[dict]:
    markets = db.query(Market).filter(Market.status == MarketStatus.OPEN).all()
    recs = []
    for market in markets:
        rec = evaluate_market(db, market)
        if rec and rec["confidence"] >= min_confidence:
            recs.append(rec)

    # Rank by risk-adjusted edge: EV weighted by how much we trust the estimate.
    recs.sort(key=lambda r: r["expected_value_per_dollar"] * r["confidence"], reverse=True)
    return recs[:limit]
