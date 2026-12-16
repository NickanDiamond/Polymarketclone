from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends

from app.database import get_db
from app.deps import get_current_user
from app.models import Bet, User
from app.schemas import BetCreate, BetOut
from app.services.bet_service import place_bet
from app.services.market_service import get_market_or_404

router = APIRouter(prefix="/api/bets", tags=["bets"])


@router.post("", response_model=BetOut, status_code=201)
def create_bet(
    payload: BetCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    market = get_market_or_404(db, payload.market_id)
    return place_bet(db, user, market, payload.side, payload.stake)


@router.get("/me", response_model=list[BetOut])
def my_bets(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return (
        db.query(Bet)
        .filter(Bet.user_id == user.id)
        .order_by(Bet.placed_at.desc())
        .all()
    )
