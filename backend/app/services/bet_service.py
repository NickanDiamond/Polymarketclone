from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Bet, Market, MarketStatus, Outcome, User
from app.services.market_service import record_price_point


def place_bet(db: Session, user: User, market: Market, side: Outcome, stake: float) -> Bet:
    if market.status != MarketStatus.OPEN:
        raise HTTPException(status_code=400, detail="Market is not open for betting")
    if stake <= 0:
        raise HTTPException(status_code=400, detail="Stake must be positive")
    if user.balance < stake:
        raise HTTPException(status_code=400, detail="Insufficient balance")

    price_at_bet = market.implied_yes_prob if side == Outcome.YES else 1 - market.implied_yes_prob

    user.balance -= stake
    if side == Outcome.YES:
        market.yes_pool += stake
    else:
        market.no_pool += stake

    bet = Bet(
        user_id=user.id,
        market_id=market.id,
        side=side,
        stake=stake,
        price_at_bet=price_at_bet,
    )
    db.add(bet)
    record_price_point(db, market)
    db.commit()
    db.refresh(bet)
    return bet
