import re
from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Bet, BetStatus, Market, MarketStatus, Outcome, PricePoint

PLATFORM_FEE = 0.02  # 2% rake taken from the losing pool on resolution, like a real book's vig


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "market"


def create_market(db: Session, title: str, description: str, category: str,
                   external_ref: Optional[str], close_time: Optional[datetime]) -> Market:
    base_slug = slugify(title)
    slug = base_slug
    n = 1
    while db.query(Market).filter(Market.slug == slug).first():
        n += 1
        slug = f"{base_slug}-{n}"

    market = Market(
        slug=slug,
        title=title,
        description=description,
        category=category,
        external_ref=external_ref,
        close_time=close_time,
    )
    db.add(market)
    db.commit()
    db.refresh(market)
    return market


def get_market_or_404(db: Session, market_id: int) -> Market:
    market = db.get(Market, market_id)
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")
    return market


def resolve_market(db: Session, market: Market, outcome: Outcome) -> Market:
    """Resolve a market and pay out winning bets from the combined pool.

    Classic parimutuel payout: winners split the *entire* pool (both
    sides combined), proportional to their share of the winning side's
    stake, minus a small platform fee. This is why odds move as money
    comes in but nobody's payout is locked in until resolution.
    """
    if market.status == MarketStatus.RESOLVED:
        raise HTTPException(status_code=400, detail="Market already resolved")

    winning_pool = market.yes_pool if outcome == Outcome.YES else market.no_pool
    total_pool = market.total_pool
    payout_pool = total_pool * (1 - PLATFORM_FEE) if total_pool > 0 else 0.0

    bets = db.query(Bet).filter(Bet.market_id == market.id, Bet.status == BetStatus.OPEN).all()
    for bet in bets:
        if bet.side == outcome:
            share = (bet.stake / winning_pool) if winning_pool > 0 else 0.0
            bet.payout = round(share * payout_pool, 2)
            bet.status = BetStatus.WON
            bet.user.balance += bet.payout
        else:
            bet.payout = 0.0
            bet.status = BetStatus.LOST

    market.status = MarketStatus.RESOLVED
    market.resolved_outcome = outcome
    market.resolved_at = datetime.utcnow()
    db.commit()
    db.refresh(market)
    return market


def record_price_point(db: Session, market: Market) -> None:
    db.add(PricePoint(market_id=market.id, yes_prob=market.implied_yes_prob))
