"""Seeds the database with demo users, markets, and simulated betting
history so the app (and the EV engine in particular) has something
interesting to show the moment you run it.

Usage:
    python -m app.seed
"""

import random
from datetime import datetime, timedelta

from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models import Bet, BetStatus, Market, Outcome, PricePoint, User

random.seed(7)

MARKETS = [
    dict(
        title="Will the Fed cut interest rates at the next FOMC meeting?",
        description="Resolves YES if the Federal Reserve announces a rate cut at its next scheduled meeting.",
        category="finance",
    ),
    dict(
        title="Will Bitcoin close above $150,000 before the end of the year?",
        description="Resolves YES if BTC/USD closes above $150,000 on any major exchange before Dec 31.",
        category="crypto",
    ),
    dict(
        title="Will a new frontier AI model top the major public benchmarks this quarter?",
        description="Resolves YES if a newly released model takes the top spot on at least two major public leaderboards.",
        category="tech",
    ),
    dict(
        title="Will the Warriors win their next home game?",
        description="Resolves YES if Golden State wins their next scheduled home game.",
        category="sports",
    ),
    dict(
        title="Will it rain in Vancouver this Friday?",
        description="Resolves YES if measurable precipitation is recorded at YVR on Friday.",
        category="weather",
    ),
    dict(
        title="Will a major tech company announce layoffs this month?",
        description="Resolves YES if a company with 10,000+ employees announces layoffs of 500+ roles this month.",
        category="business",
    ),
]

BOT_USERNAMES = ["quant_kay", "sharp_sam", "public_pete", "fade_the_crowd", "steady_steph"]


def _mkuser(db, email, username, password, balance, is_admin=False):
    user = User(
        email=email,
        username=username,
        hashed_password=hash_password(password),
        balance=balance,
        is_admin=is_admin,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _simulate_bet(db, user, market, side, stake, when, price_override=None):
    """Places a bet with a backdated timestamp, bypassing the live
    bet_service (which always stamps 'now') so we can build a realistic
    price history for demo purposes.
    """
    price = price_override if price_override is not None else market.implied_yes_prob
    price_at_bet = price if side == Outcome.YES else 1 - price

    user.balance -= stake
    if side == Outcome.YES:
        market.yes_pool += stake
    else:
        market.no_pool += stake

    db.add(Bet(
        user_id=user.id, market_id=market.id, side=side, stake=stake,
        price_at_bet=price_at_bet, status=BetStatus.OPEN, placed_at=when,
    ))
    db.add(PricePoint(market_id=market.id, yes_prob=market.implied_yes_prob, timestamp=when))
    db.commit()


def seed():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    if db.query(User).filter(User.email == "admin@example.com").first():
        print("Already seeded — skipping. Delete predictionmkt.db to reseed from scratch.")
        return

    admin = _mkuser(db, "admin@example.com", "admin", "admin1234", balance=1000, is_admin=True)
    demo = _mkuser(db, "demo@example.com", "demo", "demo1234", balance=1000)
    bots = [
        _mkuser(db, f"{name}@bots.local", name, "botpass123", balance=random.uniform(2000, 8000))
        for name in BOT_USERNAMES
    ]

    now = datetime.utcnow()

    for i, spec in enumerate(MARKETS):
        market = Market(title=spec["title"], description=spec["description"],
                         category=spec["category"])
        # slug + close_time via the same helper the API uses
        from app.services.market_service import slugify
        market.slug = slugify(spec["title"])
        market.close_time = now + timedelta(days=random.randint(3, 21))
        db.add(market)
        db.commit()
        db.refresh(market)

        # Phase 1: a couple weeks of steady, roughly-consensus betting from
        # multiple bots, oscillating gently around some "true" probability.
        true_prob = random.uniform(0.3, 0.7)
        start = now - timedelta(days=12)
        for step in range(24):
            when = start + timedelta(hours=step * 12 + random.uniform(-2, 2))
            bettor = random.choice(bots)
            noise = random.gauss(0, 0.05)
            side = Outcome.YES if random.random() < min(max(true_prob + noise, 0.05), 0.95) else Outcome.NO
            stake = round(random.uniform(20, 120), 2)
            if bettor.balance >= stake:
                _simulate_bet(db, bettor, market, side, stake, when)

        # Phase 2 (only for some markets): a single large, recent bet that
        # whipsaws the pooled price away from its multi-day average — the
        # exact pattern HistoricalDriftEstimator is designed to catch.
        if i % 2 == 0:
            whale = random.choice(bots)
            swing_side = Outcome.YES if market.implied_yes_prob < 0.5 else Outcome.NO
            stake = min(round(market.total_pool * random.uniform(1.2, 2.0), 2), whale.balance)
            if stake > 10:
                _simulate_bet(db, whale, market, swing_side, stake, now - timedelta(minutes=20))

    db.close()
    print("Seeded 2 demo accounts, 5 bot users, and 6 markets with simulated betting history:")
    print("  admin@example.com / admin1234  (is_admin — can create/resolve markets)")
    print("  demo@example.com  / demo1234")


if __name__ == "__main__":
    seed()
