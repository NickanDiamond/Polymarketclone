from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import RecommendationOut
from app.services.ev_engine import get_recommendations

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


@router.get("", response_model=list[RecommendationOut])
def list_recommendations(
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Ranked list of open markets our EV engine thinks are mispriced,
    with a suggested side and the reasoning behind it. See
    app/services/ev_engine.py for the methodology.
    """
    return get_recommendations(db, limit=limit)
