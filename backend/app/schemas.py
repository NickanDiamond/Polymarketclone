from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models import BetStatus, MarketStatus, Outcome

# ---------- Auth ----------


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    username: str
    balance: float
    is_admin: bool

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Markets ----------


class MarketCreate(BaseModel):
    title: str
    description: str = ""
    category: str = "general"
    external_ref: str | None = None
    close_time: datetime | None = None


class MarketOut(BaseModel):
    id: int
    slug: str
    title: str
    description: str
    category: str
    source: str
    status: MarketStatus
    resolved_outcome: Outcome | None
    yes_pool: float
    no_pool: float
    implied_yes_prob: float
    close_time: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


class ResolveMarket(BaseModel):
    outcome: Outcome


# ---------- Bets ----------


class BetCreate(BaseModel):
    market_id: int
    side: Outcome
    stake: float = Field(gt=0)


class BetOut(BaseModel):
    id: int
    market_id: int
    side: Outcome
    stake: float
    price_at_bet: float
    status: BetStatus
    payout: float | None
    placed_at: datetime

    class Config:
        from_attributes = True


# ---------- Recommendations ----------


class RecommendationOut(BaseModel):
    market_id: int
    slug: str
    title: str
    market_prob: float
    fair_prob: float
    edge: float  # fair_prob - market_prob, signed
    suggested_side: Outcome
    expected_value_per_dollar: float
    confidence: float
    estimator: str
    rationale: str
