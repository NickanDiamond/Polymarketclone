from typing import Optional

from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Query

from app.database import get_db
from app.deps import get_current_admin
from app.models import Market, MarketStatus, User
from app.schemas import MarketCreate, MarketOut, ResolveMarket
from app.services.market_service import create_market, get_market_or_404, resolve_market

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("", response_model=list[MarketOut])
def list_markets(
    category: Optional[str] = None,
    status: Optional[MarketStatus] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Market)
    if category:
        query = query.filter(Market.category == category)
    if status:
        query = query.filter(Market.status == status)
    return query.order_by(Market.created_at.desc()).all()


@router.get("/{market_id}", response_model=MarketOut)
def get_market(market_id: int, db: Session = Depends(get_db)):
    return get_market_or_404(db, market_id)


@router.post("", response_model=MarketOut, status_code=201)
def admin_create_market(
    payload: MarketCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
):
    return create_market(
        db,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        external_ref=payload.external_ref,
        close_time=payload.close_time,
    )


@router.post("/{market_id}/resolve", response_model=MarketOut)
def admin_resolve_market(
    market_id: int,
    payload: ResolveMarket,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
):
    market = get_market_or_404(db, market_id)
    return resolve_market(db, market, payload.outcome)
