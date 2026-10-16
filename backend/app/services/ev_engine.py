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

from sqlalchemy.orm import Session

import httpx

from app.config import settings
from app.models import Market, MarketStatus, Outcome, PricePoint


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

    def estimate(self, db: Session, market: Market) -> Estimate | None:
        raise NotImplementedError


class HistoricalDriftEstimator(FairValueEstimator):
    """Time-weighted average price vs. current price, in thin markets."""

    name = "historical_drift"
    MIN_POINTS = 3

    def applies_to(self, market: Market) -> bool:
        return True

    def estimate(self, db: Session, market: Market) -> Estimate | None:
        points: list[PricePoint] = list(market.price_points)
        if len(points) < self.MIN_POINTS:
            return None

        # Time-weight each observed price by how long it held before the
        # next bet changed it (last point weighted up to "now").
        weighted_sum = 0.0
        weight_total = 0.0
        for i, point in enumerate(points):
            start = point.timestamp
            end = points[i + 1].timestamp if i + 1 < len(points) else start
            weight = max((end - start).total_seconds(), 1.0) if i + 1 < len(points) else 1.0
            weighted_sum += point.yes_prob * weight
            weight_total += weight

        fair_prob = weighted_sum / weight_total if weight_total > 0 else market.implied_yes_prob
        fair_prob = min(max(fair_prob, 0.01), 0.99)

        # Confidence grows with sample size and pool depth (a price move
        # backed by real money on a well-sampled market is more likely
        # to be "correct" than a swing on a market with 2 bets total).
        sample_conf = min(1.0, len(points) / 20)
        depth_conf = min(1.0, market.total_pool / 500)
        confidence = round(0.5 * sample_conf + 0.5 * depth_conf, 3)

        drift = fair_prob - market.implied_yes_prob
        rationale = (
            f"Time-weighted average price ({fair_prob:.2f}) differs from the current "
            f"price ({market.implied_yes_prob:.2f}) by {abs(drift):.2f}, based on "
            f"{len(points)} price snapshots and ${market.total_pool:.0f} of pooled stake."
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

    def estimate(self, db: Session, market: Market) -> Estimate | None:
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
            f"probability at {fair_prob:.2f}, vs. this market's pooled price of "
            f"{market.implied_yes_prob:.2f}."
        )
        return Estimate(fair_prob=fair_prob, confidence=confidence, estimator=self.name,
                         rationale=rationale)


ESTIMATORS: list[FairValueEstimator] = [ExternalOddsEstimator(), HistoricalDriftEstimator()]


def _ev_per_dollar(fair_prob: float, price: float) -> float:
    price = min(max(price, 0.001), 0.999)
    return fair_prob / price - 1


def evaluate_market(db: Session, market: Market) -> dict | None:
    """Run every applicable estimator on `market`, keep the most confident
    result, and turn it into a ranked recommendation dict (or None if no
    estimator produced a usable signal, or the edge is negative).
    """
    best: Estimate | None = None
    for estimator in ESTIMATORS:
        if not estimator.applies_to(market):
            continue
        result = estimator.estimate(db, market)
        if result and (best is None or result.confidence > best.confidence):
            best = result

    if best is None:
        return None

    price = market.implied_yes_prob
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
