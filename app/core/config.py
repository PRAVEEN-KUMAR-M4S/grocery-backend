from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment variables / .env file."""

    APP_NAME: str = "Authentication API"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    # Comma-separated list of allowed browser origins (no wildcards).
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    # Local SQLite database. Relative paths are resolved from the project directory.
    SQLITE_DB_PATH: str = "data/auth.db"

    # Razorpay. Empty keys keep the app running but payment creation returns 503.
    # The key secret stays on the server; never send it to Flutter.
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_BASE_URL: str = "https://api.razorpay.com/v1"
    RAZORPAY_CURRENCY: str = "INR"
    # Separate secret from the Razorpay dashboard webhook settings.
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # Our own auth. JWT_SECRET is required: no default, so a missing secret fails
    # loudly at startup instead of signing tokens with a guessable key.
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_TTL_MINUTES: int = 60
    REFRESH_TOKEN_TTL_DAYS: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_jwt_secret(self):
        if not self.JWT_SECRET.strip():
            raise ValueError(
                "JWT_SECRET is required; copy .env.example to .env and set a "
                "strong secret"
            )
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
