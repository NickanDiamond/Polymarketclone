from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.routers import auth, bets, markets, recommendations

# Creates tables on first run against a fresh SQLite file. For a real
# deployment you'd swap this for Alembic migrations, but for a
# from-scratch demo project this keeps setup to "pip install && run".
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Edge — Prediction Markets API",
    description=(
        "A Polymarket/Kalshi-style pooled prediction market, plus an EV "
        "engine that flags mispriced markets. See app/services/ev_engine.py."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(markets.router)
app.include_router(bets.router)
app.include_router(recommendations.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
