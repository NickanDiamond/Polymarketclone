import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class MarketStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"  # betting closed, awaiting resolution
    RESOLVED = "RESOLVED"


class Outcome(str, enum.Enum):
    YES = "YES"
    NO = "NO"


class BetStatus(str, enum.Enum):
    OPEN = "OPEN"
    WON = "WON"
    LOST = "LOST"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    balance = Column(Float, nullable=False, default=1000.0)
    is_admin = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    bets = relationship("Bet", back_populates="user")


class Market(Base):
    """A binary (YES/NO) prediction market with pooled/parimutuel staking.

    yes_pool / no_pool are the running totals staked on each side.
    The market-implied probability of YES is simply
        yes_pool / (yes_pool + no_pool)
    which is what the recommendation engine compares against its own
    fair-value estimate to look for mispriced markets.
    """

    __tablename__ = "markets"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String, unique=True, index=True, nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    category = Column(String, default="general", index=True)

    # Optional hook for the ExternalOddsEstimator: a key the odds provider
    # would recognize (e.g. a team/event id). Also doubles as the ingested
    # market's id/ticker on its source exchange (Polymarket condition id,
    # Kalshi ticker) — combined with `source` it's the upsert key ingest.py
    # uses to avoid creating duplicate rows on every poll.
    external_ref = Column(String, nullable=True, index=True)

    # "local" (hand-seeded/demo), "polymarket", or "kalshi". Ingested
    # markets get their yes_pool/no_pool *seeded* once from the real
    # exchange's price at creation time — after that, local betting is
    # what moves the price, independent of the real market. See
    # services/ingest.py.
    source = Column(String, nullable=False, default="local", index=True)

    yes_pool = Column(Float, nullable=False, default=0.0)
    no_pool = Column(Float, nullable=False, default=0.0)

    status = Column(Enum(MarketStatus), nullable=False, default=MarketStatus.OPEN)
    resolved_outcome = Column(Enum(Outcome), nullable=True)

    close_time = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    bets = relationship("Bet", back_populates="market")
    price_points = relationship(
        "PricePoint", back_populates="market", order_by="PricePoint.timestamp"
    )
    external_price_points = relationship(
        "ExternalPricePoint", back_populates="market", order_by="ExternalPricePoint.timestamp"
    )

    @property
    def total_pool(self) -> float:
        return self.yes_pool + self.no_pool

    @property
    def implied_yes_prob(self) -> float:
        """Market-implied probability of YES, i.e. the 'price'.

        Starts at 0.5 with an empty book so a brand-new market doesn't
        divide by zero or look artificially certain.
        """
        total = self.total_pool
        if total <= 0:
            return 0.5
        return self.yes_pool / total


class Bet(Base):
    __tablename__ = "bets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)

    side = Column(Enum(Outcome), nullable=False)
    stake = Column(Float, nullable=False)

    # Snapshots taken at bet time, useful for showing the user what price
    # they got in on and for auditing the EV engine's recommendations later.
    price_at_bet = Column(Float, nullable=False)

    status = Column(Enum(BetStatus), nullable=False, default=BetStatus.OPEN)
    payout = Column(Float, nullable=True)  # filled in on resolution

    placed_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="bets")
    market = relationship("Market", back_populates="bets")


class PricePoint(Base):
    """A time-series snapshot of a market's implied YES probability.

    Appended on every bet. The recommendation engine's offline
    HistoricalDriftEstimator uses this series to detect momentum /
    mean-reversion patterns without needing any external data source.
    """

    __tablename__ = "price_points"

    id = Column(Integer, primary_key=True, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)
    yes_prob = Column(Float, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    market = relationship("Market", back_populates="price_points")


class ExternalPricePoint(Base):
    """A time-series snapshot of a REAL exchange's reported price for an
    ingested market (source="polymarket" or "kalshi") — e.g. Polymarket's
    CLOB mid-price or Kalshi's last trade price, converted to a 0-1 YES
    probability.

    This is kept separate from PricePoint (which tracks *our own* pooled
    price, driven only by local bets) so the two never get mixed: for an
    ingested market, PricePoint reflects what our users think, while
    ExternalPricePoint reflects what the real market thinks. The EV
    engine's HistoricalDriftEstimator and the backtest script both read
    this table for ingested markets.
    """

    __tablename__ = "external_price_points"

    id = Column(Integer, primary_key=True, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)
    yes_prob = Column(Float, nullable=False)
    timestamp = Column(DateTime, nullable=False, index=True)

    market = relationship("Market", back_populates="external_price_points")
