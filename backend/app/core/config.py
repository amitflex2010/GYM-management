"""Application settings, read from GYMFLOW_* environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GYMFLOW_")

    environment: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    db_host: str = "localhost"
    db_port: int = 5434
    db_user: str = "gymflow"
    db_password: SecretStr  # no default: a missing secret must fail at startup
    db_name: str = "gymflow"
    db_connect_timeout_seconds: int = 3
    # A query that runs longer than this is stopped, so one slow request cannot hold the database.
    db_statement_timeout_seconds: int = 30
    db_pool_size: int = 10
    db_pool_overflow: int = 10
    db_pool_wait_seconds: int = 10

    # Where the web app is served. Used for account links and the cross-site request check.
    frontend_url: str = "http://localhost:5173"
    # Host names the MCP endpoint answers to (guards against DNS rebinding), comma separated.
    # What is written to a gate tag in front of the code. A custom scheme opens the app on Android;
    # iPhones need an https link on a domain you own (see docs/mobile-app.md).
    nfc_tag_link: str = "gymflow://tap"
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*"
    # The assistant is off until a key is given. Its questions and the data its tools read
    # are sent to OpenAI.
    openai_api_key: SecretStr = SecretStr("")
    assistant_model: str = "gpt-5.4-mini"
    # Outgoing email. Without a host and a sender nothing is sent.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_starttls: bool = True
    email_from: str = ""
    # What the scheduler (n8n) presents to run reminders. Empty: that endpoint is closed.
    automation_key: SecretStr = SecretStr("")
    session_idle_minutes: int = 120
    session_absolute_hours: int = 12
    invitation_ttl_hours: int = 72
    password_reset_ttl_minutes: int = 60
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    @model_validator(mode="after")
    def _safe_in_production(self):
        """Refuses to start a production server that would send session cookies in the clear."""
        if self.environment == "production" and not self.frontend_url.startswith("https://"):
            raise ValueError("GYMFLOW_FRONTEND_URL must be an https address in production")
        return self

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
