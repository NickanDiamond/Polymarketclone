from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central app config, loaded from environment variables / .env.

    Keeping this in one place (instead of scattered os.environ calls)
    is what lets the same codebase run against SQLite locally and
    Postgres in production without touching business logic.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    secret_key: str = "dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24  # 24h, fine for a demo app

    database_url: str = "sqlite:///./predictionmkt.db"
    starting_balance: float = 1000.0

    odds_api_key: Optional[str] = None

    # Comma-separated list of allowed frontend origins, e.g.
    #   https://edge-nick.vercel.app,http://localhost:5173
    # Needed because the frontend (Vercel) and backend (Railway) are
    # deployed separately, on different domains — see README "Deploying".
    cors_origins: str = "http://localhost:5173"

    # Pulls real markets from Polymarket + Kalshi on a timer (see
    # services/ingest.py). Off by default under pytest (conftest.py sets
    # SCHEDULER_ENABLED=false) so test runs never make live network calls.
    scheduler_enabled: bool = True
    ingest_interval_minutes: int = 15

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
