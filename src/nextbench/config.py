"""Application configuration via environment variables."""

from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    log_format: str = "json"
    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = "sqlite+aiosqlite:///./nextbench.db"
    base_url: str = "http://localhost:8000"
    demo_mode: bool = False
    auth0_issuer: str = ""
    auth0_client_id: str = ""
    auth0_client_secret: SecretStr = SecretStr("")
    allowed_emails: str = ""
    # New homepage access requests stored per hour, across all visitors.
    access_requests_per_hour: int = 100
    csrf_secret: SecretStr = SecretStr("")

    model_config = {"env_prefix": "NEXTBENCH_", "env_file": ".env", "extra": "ignore"}

    @model_validator(mode="after")
    def validate_security(self) -> "Settings":
        if self.environment == "production":
            if self.demo_mode or not self.base_url.startswith("https://"):
                raise ValueError("Production requires HTTPS and forbids demo mode")
            if not self.database_url.startswith("postgresql+asyncpg://"):
                raise ValueError("Production requires a postgresql+asyncpg:// URL")
            if not all(
                (
                    self.auth0_issuer,
                    self.auth0_client_id,
                    self.auth0_client_secret.get_secret_value(),
                    self.csrf_secret.get_secret_value(),
                    self.allowed_emails,
                )
            ):
                raise ValueError("Production requires configured authentication")
        return self


settings = Settings()
