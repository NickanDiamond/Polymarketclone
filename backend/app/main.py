import logging
from contextlib import asynccontextmanager
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers import admin, auth, bets, markets, recommendations
from app.services.ingest import run_full_ingest

# Creates tables on first run against a fresh SQLite file. For a real
# deployment you'd swap this for Alembic migrations, but for a
# from-scratch demo project this keeps setup to "pip install && run".
Base.metadata.create_all(bind=engine)

logger = logging.getLogger("edge")
scheduler = AsyncIOScheduler()


def _ingest_job():
    db = SessionLocal()
    try:
        result = run_full_ingest(db)
        logger.info("Scheduled ingest: %s", result)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.scheduler_enabled:
        # next_run_time=now gives an immediate first run on boot, so a
        # freshly deployed (or freshly woken) instance doesn't sit with
        # only demo markets for 15 minutes before anything real shows up.
        scheduler.add_job(
            _ingest_job,
            "interval",
            minutes=settings.ingest_interval_minutes,
            next_run_time=datetime.utcnow(),
            id="ingest",
            replace_existing=True,
        )
        scheduler.start()
    yield
    if settings.scheduler_enabled:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="Edge — Prediction Markets API",
    description=(
        "A Polymarket/Kalshi-style pooled prediction market, plus an EV "
        "engine that flags mispriced markets. See app/services/ev_engine.py."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(markets.router)
app.include_router(bets.router)
app.include_router(recommendations.router)
app.include_router(admin.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
