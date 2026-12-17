# Edge — Pooled Prediction Markets + a "good bets" EV engine

A Polymarket/Kalshi-style prediction market app: create binary (YES/NO)
markets, bet against a shared pool, and get paid out proportionally when
the market resolves. On top of the market itself, an EV engine scans
every open market, estimates a "fair" probability independent of the
current pooled price, and surfaces the ones that look mispriced enough
to be worth a bet — the "Recommended Bets" tab.

Markets aren't only hand-seeded demo data: a scheduler pulls real,
currently-open markets from Polymarket and Kalshi every 15 minutes (no
API key or wallet needed for either), so the app has live markets to
show, and a backtest script grades the recommendation engine against
real resolved markets — not just a plausible-sounding story.

**Stack:** Python / FastAPI / SQLAlchemy backend, React (Vite) frontend,
SQLite by default (swap in Postgres via one env var).

## Highlights

Beyond the CRUD layer (auth, markets, bets), the most interesting pieces
are:

- `backend/app/services/market_service.py` — the pari-mutuel resolution
  math (winners split the pool proportional to their stake, minus a
  platform fee).
- `backend/app/services/ev_engine.py` — the recommendation engine. It's
  a small strategy pattern with two pluggable "fair value" estimators
  (an offline time-weighted-average / mean-reversion model, and an
  optional live sportsbook-odds devigger), and a standard EV formula
  (`fair_prob / price - 1`) to rank markets by how mispriced they look.
- `backend/app/services/ingest.py` — pulls real markets + their price
  history from Polymarket and Kalshi's public (no-auth) APIs, on a
  15-minute scheduler, with per-record error handling so one malformed
  listing or a provider outage never takes down the whole ingest run.
- `backend/app/backtest.py` — grades the engine against real resolved
  markets with a proper look-ahead-bias guard (see "Backtest" below) and
  reports honestly, including where it *doesn't* beat the market.

## Project layout

```
backend/
  app/
    main.py                 FastAPI app, router wiring, ingest scheduler (lifespan)
    models.py                SQLAlchemy models: User, Market, Bet, PricePoint,
                              ExternalPricePoint
    schemas.py                Pydantic request/response schemas
    auth.py / deps.py          JWT auth, password hashing, current-user dependency
    routers/                   auth, markets, bets, recommendations, admin
    services/
      market_service.py        market creation, resolution + payout math
      bet_service.py           placing a bet against the pool
      ev_engine.py              the recommendation / mispricing engine
      ingest.py                 Polymarket + Kalshi fetch/parse/upsert
    backtest.py                CLI: grades the engine against resolved markets
    seed.py                    demo users + local markets + simulated betting history
  tests/                      pytest suite (auth, betting math, EV engine, ingest
                               parsing, backtest math — 65 tests, no live network)
frontend/
  src/
    pages/                     Markets, MarketDetail, Recommendations, Portfolio, auth
    components/                 MarketCard, BetForm, EdgeBadge, Navbar
    context/AuthContext.jsx     JWT session handling
    api.js                      fetch wrapper for the backend (configurable base URL)
```

## Running it locally

### Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # defaults are fine for local dev
python -m app.seed            # creates demo users + 6 local markets with betting history
uvicorn app.main:app --reload --port 8000
```

On boot, the scheduler immediately polls Polymarket + Kalshi once (then
every 15 minutes) and pulls in real open markets alongside the seeded
demo ones. Set `SCHEDULER_ENABLED=false` in `.env` to stay fully offline.

Demo accounts created by the seed script:

- `admin@example.com` / `admin1234` (can create + resolve markets, and
  trigger an ingest run on demand: `POST /api/admin/ingest/run`)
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

65 tests covering auth, market/bet creation, insufficient-balance
rejection, pari-mutuel payout math, the EV engine's estimator logic
(including a synthetic "whipsawed price" scenario, ingested-market
history, and that confidence/price comparisons use the real exchange's
latest quote rather than a stale seeded pool), Polymarket/Kalshi
response parsing and fetch pagination against fixture JSON (including
that an ambiguous closed price is left unresolved and that a two-outcome
non-Yes/No market is skipped rather than mislabeled), the admin ingest
endpoint's auth, and the backtest's Brier-score math and look-ahead-bias
guard (including a regression test proving the snapshot anchors on the
real close time, not on when our own scheduler noticed the resolution).
None of this hits a live network — see "A note on verifying the ingest
code" below.

## How the market mechanics work

Each market has a `yes_pool` and `no_pool` — running totals of money
staked on each side. The market's displayed "price" is just
`yes_pool / (yes_pool + no_pool)`. When you place a bet, your stake is
added to the relevant pool (this is what moves the price — no separate
matching engine, more like a horse-racing tote board or Augur v1 than a
central limit order book). When an admin resolves the market, the
*entire* pool (both sides combined, minus a 2% platform fee) is split
among winners in proportion to their stake in the winning side.

## How real markets get in

`services/ingest.py` polls two public, no-auth-required endpoints:

- **Polymarket** — market listings from the Gamma API
  (`gamma-api.polymarket.com/markets`), price history from the CLOB
  API's `/prices-history`, keyed by the YES outcome's token id.
- **Kalshi** — market listings from `/trade-api/v2/markets` (cursor
  paginated), price history from `/candlesticks` (or the
  `/historical/markets/{ticker}/candlesticks` variant for markets that
  settled before Kalshi's historical-data cutover).

A new market is upserted keyed by `(source, external_ref)` and its
`yes_pool`/`no_pool` are **seeded once**, from the real exchange's price
at creation, so our implied price starts out matching reality — after
that, ingestion never touches the pool again, so local betting activity
genuinely drives the price from there (a nice side effect: you can watch
whether your users or the real market end up more accurate). Every poll
also appends the real exchange's current price to a separate
`ExternalPricePoint` table, which is what the EV engine and the backtest
read for "past prices" on an ingested market — not the pool, which has
no history for a market nobody's bet on yet. The exchange's own reported
close/settlement timestamp is also captured onto `Market.close_time` at
ingest — this matters for the backtest (see below).

A market only gets auto-resolved when we're actually confident we know
the winner, not just because the exchange marked it "closed":

- **Polymarket** marks a market `closed` the moment trading stops, which
  can be well before a result is confirmed (e.g. pending an oracle/UMA
  resolution). So a closed Polymarket market's final price only counts
  as a resolution when it's clearly converged (≥0.98 or ≤0.02) — a
  closed-but-still-ambiguous price (say, 0.6) is left as `CLOSED`
  (betting stopped, no outcome guessed) rather than resolved off a coin
  flip on which side of 0.5 it landed on.
- **Kalshi** only resolves when its own `result` field says `yes`/`no`
  on a `settled` market, which was already an explicit signal rather
  than a guess.

Fetch coverage is deliberately broader than "grab whatever page comes
back first": `fetch_polymarket_markets()` paginates (ordered by volume,
highest first) instead of pulling one arbitrarily-ordered page of 100,
and `fetch_kalshi_markets()` scans `open` **and** `closed` **and**
`settled` status, not just `open` — a market we're already tracking
stops appearing in an open-only listing the instant it closes, so an
open-only scan could create a market but could never observe it closing
or settling again.

YES-side detection is strict on purpose: a market is only treated as a
binary market if its outcome labels are literally `{"yes", "no"}`. Two
outcomes alone isn't enough — a two-team matchup or a threshold market
also has exactly two outcomes, and guessing "position 0 is YES" for
those would mislabel them; such markets are skipped rather than
guessed at.

Both providers' fetch/parse code is split on purpose:
`fetch_polymarket_markets()` / `fetch_kalshi_markets()` do the network
I/O, while `parse_polymarket_market()` / `parse_kalshi_market()` are
pure functions (dict in, normalized dict out) tested against hand-built
fixture JSON in `tests/test_ingest.py` — that's what makes the parsing
logic testable without hitting the network at all.

### A note on verifying the ingest code

This was originally built in a sandboxed environment whose network
egress doesn't reach `gamma-api.polymarket.com`, `clob.polymarket.com`,
or `api.elections.kalshi.com` — so the first pass at the parsing logic
was based on each exchange's published API docs, not a live response
seen firsthand. It's since been run against both exchanges' real APIs:

* **Polymarket — confirmed working.** A live ingest run pulled 578 real
  markets from the Gamma API with zero parse errors.
* **Kalshi — initially broken, now fixed after a live field-name
  correction.** The first live run returned 0 markets with no errors
  (silently-failing-closed, not a crash — but still wrong). Hitting
  `/trade-api/v2/markets` directly turned up three real mismatches
  between the docs-based code and what the API actually returns:
  `last_price`/`yes_bid`/`yes_ask` (the integer-cents fields) came back
  null on every market sampled, with the real price only in the
  decimal-dollar fields (`last_price_dollars`, etc., already 0-1 scale
  rather than cents); a closed/settled market's own `status` field reads
  "determined"/"finalized", not literally "closed"/"settled"; and
  Kalshi's current "open" listing is dominated by multivariate "combo"
  markets (several legs bundled under one ticker) rather than plain
  binaries, which `parse_kalshi_market()` now detects and skips instead
  of mangling into a garbage merged title. `parse_kalshi_market()` and
  its tests were updated to match, and a follow-up live ingest confirmed
  it: 35 real Kalshi markets ingested with zero errors (up from 0).

A separate live run of the backtest's own price-history backfill
(`backfill_price_history`, used to pull a resolved market's *full*
history rather than just whatever's been polled since this app started
running) turned up two more real mismatches, now fixed: Polymarket's
Gamma API returns zero matches for an already-closed market's
`condition_ids` unless `closed=true` is passed explicitly (it defaults
to open-only); and Kalshi's `/candlesticks` endpoint flatly rejects a
request with no `start_ts`/`end_ts` ("Query argument start_ts is
required, but not found") — both calls now pass those explicitly.

With those two fixed, backfilling 170 real resolved markets turned up a
third, bigger one: Polymarket's old CLOB `/prices-history` endpoint
(what `fetch_polymarket_price_history()` was built against) is fully
retired — every single call returned HTTP 410 with
`{"error": "CLOB price history has been retired", "migration":
"https://data-api.polymarket.com/v2/prices-history", ...}`. Polymarket
replaced it with a new Data API endpoint with a different base URL,
different param names (`token_id` instead of `market`; `interval`
unchanged), cursor-based pagination (`pagination.has_more` /
`pagination.next_cursor`), and a different response shape
(`{"data": [{"timestamp", "price", "resolution_seconds"}], ...}`
instead of `{"history": [{"t", "p"}]}`). `fetch_polymarket_price_history()`
was rewritten against the new endpoint (confirmed from Polymarket's own
current docs, not guessed) with full cursor pagination.

With real price history finally flowing in (2,531 points backfilled
across 170 resolved markets on a live run), the backtest *still* found
nothing eligible — tracked down to a fourth bug, and a genuinely subtle
one: every ingested market's `close_time` was `None` in the database.
Polymarket's `closedTime` field came back from a live call as
`"2026-04-21 21:06:26+00"` — a space instead of `T`, and a UTC offset
with no minutes (`+00` rather than `+00:00`). `datetime.fromisoformat()`
only started accepting a format that loose in Python 3.11; on Python 3.9
(confirmed to be what a real deploy of this app actually runs) it raises
`ValueError`, which `_parse_timestamp()` was built to catch and return
`None` from — exactly the intended "don't crash the ingest run on a
field we can't parse" behavior, just triggering on every market instead
of none. This is the same family of bug as the earlier `X | None` /
Python 3.9 issue: invisible in this project's own dev environment (a
newer Python), only surfacing on the Python version actually used to
run it. `_parse_timestamp()` now normalizes a trailing bare `+HH`/`-HH`
offset to `+HH:00` before parsing, which works on every supported Python
version rather than just whichever one happens to be testing it.

Every parse function is still defensive (skips rather than crashes on
anything unexpected) and each per-market failure is caught individually
so one bad record never kills the whole batch. If a provider changes a
field again, `ingest.py`'s `parse_*` functions are the only place that
needs a fix — check `GET /api/markets` for polymarket/kalshi-sourced
rows, or the server logs after `POST /api/admin/ingest/run`.

## How the recommendation engine works

For every open market, `ev_engine.py` runs whichever fair-value
estimators apply:

1. **HistoricalDriftEstimator** (always on) computes a time-weighted
   average price and compares it to the *current* price. For an
   ingested market this uses the real exchange's own price history
   (`ExternalPricePoint`); for a local demo market (or an ingested one
   that's too new to have real history yet) it falls back to our own
   pool's bet-driven history (`PricePoint`). A market whose price just
   got knocked around by one big move away from a long, stable average
   is exactly the kind of mispricing this catches — the idea being that
   thin liquidity lets a single large bettor (or trade) move the price
   further than the "true" consensus probability would justify.

   "Current price" here is **never** the ingested market's `yes_pool`/
   `no_pool`-implied price — that pool is seeded once at ingest and, with
   no local bets on an obscure real-world market, just sits frozen at
   whatever the real price happened to be on ingest day. Comparing fresh
   history against a stale, frozen number would flag "mispricing" that's
   really just time passing. Instead, for any non-local market the
   engine compares against the *latest* `ExternalPricePoint` — the real
   exchange's own most recent quote (see `ev_engine.current_price()`).

   Confidence is scaled the same way: pool depth is a real signal for a
   local market (real users staked real money), but for an ingested
   market it's just the synthetic seed value, so it would otherwise
   saturate confidence at 1.0 for every ingested market regardless of
   how much real price history backs the estimate. For a non-local
   market, confidence comes from sample size alone (how many real price
   points we've actually collected); pool depth only factors in for
   local, bet-driven markets.

2. **ExternalOddsEstimator** (optional — needs a free API key from
   [the-odds-api.com](https://the-odds-api.com/), set as `ODDS_API_KEY`
   in `.env`) pulls live sportsbook odds for markets tagged with an
   `external_ref` that matches a sportsbook-covered event, devigs the
   two-way line, and treats the resulting consensus probability as fair
   value. Off by default since it needs a live key and a sportsbook
   match.

Whichever estimator applies (and has the higher confidence, if both do)
produces a `fair_prob`. The engine then computes expected value per
dollar staked using the same math professional bettors use for
share-priced markets: `EV = fair_prob / price - 1`. Markets are ranked
by `EV × confidence` and the top N (positive-EV only) are returned from
`GET /api/recommendations`.

## Backtest

```bash
cd backend
source .venv/bin/activate
python -m app.backtest                    # writes BACKTEST_RESULTS.md
python -m app.backtest --snapshot-hours 12
```

For every resolved, ingested market with enough recorded price history:

1. Snapshot time = `close_time` minus 24h (configurable) — **deliberately
   not** `resolved_at`. `close_time` is the real exchange's own reported
   close/settlement timestamp, captured at ingest; `resolved_at` only
   records when *our own scheduler* happened to poll and notice the
   resolution, which can be much later (e.g. the first time we ever see
   a market, it's already sitting in the exchange's closed-markets
   listing, weeks after it actually closed). Anchoring on `resolved_at`
   would let an already-resolved, already-converged price point leak
   into what's supposed to be a pre-resolution snapshot — look-ahead
   bias hiding behind processing delay instead of an obvious bug.
   `tests/test_backtest.py::test_backtest_anchors_on_close_time_not_ingestion_time`
   is a regression test for exactly this.
2. Truncate that market's `ExternalPricePoint` history to points at or
   before the snapshot — **this is the look-ahead-bias guard**: the
   engine only ever sees data a real bettor would've had at that moment,
   never the resolution itself or any price movement after the
   snapshot. `tests/test_backtest.py` has a test specifically asserting
   post-snapshot points never leak in.
3. Run the same `time_weighted_average()` the live engine uses on the
   truncated history to get the engine's `fair_prob`.
4. Score both the engine's `fair_prob` and the raw market price at the
   snapshot against the real outcome with **Brier score** (mean squared
   error between a stated probability and the 0/1 outcome — lower is
   better). This is deliberately symmetric: the engine has to actually
   beat "just use the market price," not just produce a confident number.
5. Also simulate a $1 bet at the snapshot price on whichever side the
   engine's EV math preferred, using the real resolution to compute
   realized profit.

The report states plainly whether the engine beat, tied, or lost to the
raw market price — "the engine didn't beat the market" is still an
honest, explainable result if it comes up, not something to hide.

**Known limitation:** this only backtests `HistoricalDriftEstimator`.
`ExternalOddsEstimator` isn't backtested because The Odds API's
historical-odds endpoint isn't on its free tier — there's no free way to
pull sportsbook lines as they stood in the past. The README says so
rather than quietly only testing the part that's easy to test.

Because the backtest needs *resolved* ingested markets with history from
*well before* their resolution, it has nothing to grade until the
scheduler has been running against real markets for a while. To speed
that up, `ingest.backfill_price_history(db, market)` pulls a market's
*entire* price history in one call (Polymarket's Data API price history,
or Kalshi's candlesticks) instead of waiting to accumulate it 15 minutes
at a time — useful to run once, right after a market first gets ingested
and resolves.

### Results

Ran against 99 resolved Polymarket/Kalshi markets with enough real
pre-snapshot price history (24h-before-close snapshot, no look-ahead):

| | Engine (`HistoricalDriftEstimator`) | Raw market price |
|---|---|---|
| Brier score (lower is better) | **0.1283** | **0.0573** |

**The engine did not beat the market.** It flagged 98 of those 99
markets as positive-EV bets, and a simulated $1 stake on each lost money
overall: **-35.8% average return** (-$35.11 total across 98 bets).

That's reported straight, per this project's own stated philosophy of
grading the engine honestly rather than only publishing the backtest
that flatters it. It's also not a mystery once you look at what
`time_weighted_average()` actually computes: it's a flat, whole-history
weighted average, and the backtest's "current price" is literally the
*last point in that same series*. `HistoricalDriftEstimator` is built on
a mean-reversion assumption — that a price far from its historical
average is noise that'll likely correct back — which is a reasonable
heuristic for a thin, directionless order book. But most of the 99
backtested markets (many of them in-play soccer "exact score" props)
have price histories that move in one direction for a structural reason:
as a game or event plays out, uncertainty resolves and the price
converges toward the true outcome. For those markets the "drift" the
estimator is reacting to isn't noise, it's new information arriving —
so the average lags the truth, the engine reads that lag as a buying
opportunity on the *stale* side, and the market (which had already
priced in the new information) was right. That's a real, explainable
limitation of a pure backward-looking average, not a bug in the backtest
or the EV math — see "What I'd build next" for the fix this points to.

**Known limitation, stated again here:** this table only covers the
offline `HistoricalDriftEstimator`. `ExternalOddsEstimator` isn't
backtested because The Odds API's historical-odds endpoint isn't on its
free tier.

## Deploying (Vercel + Railway)

This is a split deployment: Vercel is great for the React frontend but
is a poor fit for this backend, since it runs Python as stateless
serverless functions and this app needs a persistent process (for the
scheduler) and a filesystem SQLite can actually keep writing to.

1. **Backend → Railway.** New Project → Deploy from GitHub → this repo,
   Root Directory `backend`. Railway picks up the `Procfile` (seeds demo
   data, then starts the server). Set env vars `SECRET_KEY` (any random
   string) and, once you have it, `CORS_ORIGINS` (your Vercel URL).
2. **Frontend → Vercel.** Import the repo, Root Directory `frontend`
   (Vite auto-detected). Set `VITE_API_URL` to your Railway URL (no
   trailing slash).
3. Go back to Railway and set `CORS_ORIGINS` to your Vercel URL, then
   redeploy.

Your Vercel URL is the live link for a resume/LinkedIn — it'll be
showing real Polymarket/Kalshi markets within 15 minutes of first boot.

## What I'd build next

- A proper order-book / CLOB matching engine instead of pari-mutuel
  pooling, to more closely match how Polymarket/Kalshi actually work.
- A paid Odds API plan (or another historical-odds source) so
  `ExternalOddsEstimator` can be backtested too, not just the offline
  drift estimator.
- A recency-weighted (or explicit trend/momentum) version of
  `HistoricalDriftEstimator` — the backtest (see Results) showed the
  current flat time-weighted average gets fooled by markets whose price
  is trending toward the true outcome instead of drifting as noise;
  weighting recent points more heavily, or detecting a consistent
  one-directional trend and *not* betting against it, is the direct fix
  the backtest data points to.
- Alembic migrations instead of `create_all` — fine for a from-scratch
  demo, not how you'd evolve a schema with real user data in it.
