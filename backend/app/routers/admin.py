from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_admin
from app.models import User
from app.services.ingest import run_full_ingest

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/ingest/run")
def trigger_ingest(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)):
    """Runs the Polymarket + Kalshi ingest immediately instead of waiting
    for the next scheduled poll — handy for demos, and for a Railway free
    tier instance that was asleep and just woke up on the scheduler's
    15-minute cadence.
    """
    return run_full_ingest(db)
