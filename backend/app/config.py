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

    odds_api_key: str | None = None


settings = Settings()
