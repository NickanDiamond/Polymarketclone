# Edge — Pooled Prediction Markets + a "good bets" EV engine

A Polymarket/Kalshi-style prediction market app: create binary (YES/NO)
markets, bet against a shared pool, and get paid out proportionally when
the market resolves. On top of the market itself, an EV engine scans
every open market, estimates a "fair" probability independent of the
current pooled price, and surfaces the ones that look mispriced enough
to be worth a bet — the "Recommended Bets" tab.

**Stack:** Python / FastAPI / SQLAlchemy backend, React (Vite) frontend,
SQLite by default (swap in Postgres via one env var).

## Why this exists

This was built as a portfolio project to demonstrate backend API
design, database modeling, auth, and an actual algorithmic component —
not just CRUD. The two things worth pointing a reviewer at:

- `backend/app/services/market_service.py` — the pari-mutuel resolution
  math (winners split the pool proportional to their stake, minus a
  platform fee).
- `backend/app/services/ev_engine.py` — the recommendation engine. It's
  a small strategy pattern with two pluggable "fair value" estimators
  (an offline time-weighted-average / mean-reversion model, and an
  optional live sportsbook-odds devigger), and a standard EV formula
  (`fair_prob / price - 1`) to rank markets by how mispriced they look.
  The docstring at the top of that file explains the reasoning.

## Project layout

```
backend/
  app/
    main.py                FastAPI app + router wiring
    models.py               SQLAlchemy models (User, Market, Bet, PricePoint)
    schemas.py               Pydantic request/response schemas
    auth.py / deps.py         JWT auth, password hashing, current-user dependency
    routers/                  auth, markets, bets, recommendations
    services/
      market_service.py       market creation, resolution + payout math
      bet_service.py          placing a bet against the pool
      ev_engine.py             the recommendation / mispricing engine
    seed.py                   demo users + markets + simulated betting history
  tests/                     pytest suite (auth, betting math, EV engine)
frontend/
  src/
    pages/                    Markets, MarketDetail, Recommendations, Portfolio, auth
    components/                MarketCard, BetForm, EdgeBadge, Navbar
    context/AuthContext.jsx    JWT session handling
    api.js                     fetch wrapper for the backend
```

## Running it locally

### Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # defaults are fine for local dev
python -m app.seed            # creates demo users + 6 markets with betting history
uvicorn app.main:app --reload --port 8000
```

Demo accounts created by the seed script:

- `admin@example.com` / `admin1234` (can create + resolve markets)
- `demo@example.com` / `demo1234`

API docs: http://localhost:8000/docs (FastAPI's auto-generated Swagger UI).

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 — Vite proxies `/api/*` to the backend on
port 8000, so no CORS config is needed in dev.

### Tests

```bash
cd backend
source .venv/bin/activate
pytest
```

13 tests covering auth, market/bet creation, insufficient-balance
rejection, pari-mutuel payout math, and the EV engine's estimator logic
(including a synthetic "whipsawed price" scenario it's specifically
designed to catch).

## How the market mechanics work

Each market has a `yes_pool` and `no_pool` — running totals of money
staked on each side. The market's displayed "price" is just
`yes_pool / (yes_pool + no_pool)`. When you place a bet, your stake is
added to the relevant pool (this is what moves the price — no separate
matching engine, more like a horse-racing tote board or Augur v1 than a
central limit order book). When an admin resolves the market, the
*entire* pool (both sides combined, minus a 2% platform fee) is split
among winners in proportion to their stake in the winning side.

## How the recommendation engine works

For every open market, `ev_engine.py` runs whichever fair-value
estimators apply:

1. **HistoricalDriftEstimator** (always on) computes the market's
   time-weighted average price from `PricePoint` snapshots (recorded on
   every bet) and compares it to the *current* price. A market with a
   long, stable history that just got knocked around by one big bet
   is exactly the kind of mispricing this catches — the idea being that
   thin liquidity lets a single large bettor move the price further
   than the "true" consensus probability would justify.

2. **ExternalOddsEstimator** (optional — needs a free API key from
   [the-odds-api.com](https://the-odds-api.com/), set as `ODDS_API_KEY`
   in `.env`) pulls live sportsbook odds for markets tagged with an
   `external_ref`, devigs the two-way line, and treats the resulting
   consensus probability as the fair value. This is closer to what an
   actual arbitrage/mispricing scanner does, but needs a market that's
   actually about a sportsbook-covered event and a live key, so it's
   off by default.

Whichever estimator applies (and has the higher confidence, if both
do) produces a `fair_prob`. The engine then computes expected value per
dollar staked using the same math professional bettors use for
share-priced markets: `EV = fair_prob / price - 1`. Markets are ranked
by `EV × confidence` and the top N (positive-EV only) are returned from
`GET /api/recommendations`.

## What I'd build next

- A proper order-book / CLOB matching engine instead of pari-mutuel
  pooling, to more closely match how Polymarket/Kalshi actually work.
- A real market-resolution oracle instead of manual admin resolution
  (e.g. auto-resolving sports markets against final scores).
- A backtester for the EV engine against historical resolved markets,
  to actually measure whether the recommendations were profitable.

## Resume bullet ideas

- Built a full-stack prediction market platform (FastAPI + React) with
  JWT auth, pari-mutuel market settlement, and a REST API covering
  auth, markets, bets, and recommendations.
- Designed and implemented an expected-value recommendation engine
  using a pluggable estimator pattern, combining a time-series
  mean-reversion model with an optional live sportsbook-odds
  integration, to rank markets by risk-adjusted edge.
- Wrote a 13-test pytest suite covering auth, pari-mutuel payout
  correctness, and the recommendation engine's statistical logic,
  using dependency-injected SQLite fixtures for isolated test runs.
