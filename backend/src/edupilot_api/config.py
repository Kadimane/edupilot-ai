"""Validated application settings."""

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    """Settings loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_user: str = "edupilot"
    database_password: SecretStr
    database_name: str = "edupilot"
    database_host: str = "localhost"
    database_port: int = 5434
    log_level: str = "INFO"
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    ai_provider: str = "openai"
    ai_api_key: SecretStr | None = None
    ai_model: str = "gpt-4o-mini"
    cors_allowed_origins: str = ""

    @field_validator("ai_api_key", mode="before")
    @classmethod
    def empty_ai_key_as_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def database_url(self) -> URL:
        """Create a PostgreSQL URL with safely encoded credentials."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.database_user,
            password=self.database_password.get_secret_value(),
            host=self.database_host,
            port=self.database_port,
            database=self.database_name,
        )


def load_settings() -> Settings:
    """Load settings from environment sources configured by Pydantic."""
    # Pydantic resolves required values from environment and .env sources.
    return Settings()  # type: ignore[call-arg]
