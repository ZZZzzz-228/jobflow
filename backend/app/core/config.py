"""Application settings loaded from environment variables and .env files.

All components (API, Telegram worker, scripts) read the same Settings object,
so local Windows runs and Docker Compose runs use identical configuration
names and defaults.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [item.strip() for item in value if item.strip()]
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    """Typed application configuration."""

    model_config = SettingsConfigDict(
        # Repo-root .env is loaded first so backend/.env and .env.local can override it for local runs.
        env_file=("../.env", ".env", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Telegram Job Aggregator"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_base_url: str = "http://localhost:8000"
    frontend_origins: str | list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ]
    )
    log_level: str = "INFO"
    log_json: bool = False
    timezone: str = "UTC"

    # Database
    database_url: str = ""
    database_url_sync: str = ""
    database_echo: bool = False
    database_pool_size: int = 10

    # Redis
    redis_url: str = ""
    redis_queue_name: str = "jobagg:arq"

    # Security
    jwt_secret: str = "change-me-in-production-please-use-openssl-rand-hex-32"
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 60
    jwt_refresh_ttl_days: int = 14
    app_encryption_key: str = ""
    instance_lock_key: str = "jobagg-instance-lock"
    instance_lock_ttl_seconds: int = 30
    admin_email: str = "admin@example.com"
    admin_password: str = ""
    admin_username: str = "admin"

    # Public login is independent from the Telegram collector.
    login_origin: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    telegram_login_client_id: str = ""
    telegram_login_client_secret: str = ""
    smtp_host: str = ""
    smtp_port: int = Field(587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # Data locations
    data_dir: Path = Path("./data")
    telegram_session_dir: Path = Path("./data/telegram")
    telegram_credentials_file: Path = Path("./data/secrets/telegram.json")

    # Telegram
    telegram_api_id: int | None = None
    telegram_api_hash: str = ""
    telegram_phone: str = ""

    # Collector
    collector_enabled: bool = False
    collector_initial_import_days: int = 7
    collector_reconnect_delay_seconds: int = 5
    collector_max_queue: int = 1000
    collector_batch_size: int = 100

    # Parser / discovery
    parser_max_text_length: int = 20000
    dedup_similarity_threshold: float = 0.86
    discovery_enabled: bool = True
    discovery_catalog_urls: str | list[str] = Field(default_factory=list)
    discovery_max_candidates_per_query: int = 100
    discovery_request_timeout_seconds: float = 15.0

    # Rate limits
    rate_limit_auth_per_minute: int = 10
    rate_limit_api_per_minute: int = 240
    rate_limit_discovery_per_minute: int = 20

    @field_validator("frontend_origins", "discovery_catalog_urls", mode="before")
    @classmethod
    def _parse_list(cls, value: object) -> object:
        if isinstance(value, str):
            return _split_csv(value)
        return value

    @field_validator("telegram_api_id", mode="before")
    @classmethod
    def _parse_optional_int(cls, value: object) -> object:
        if value in ("", None):
            return None
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"

    @property
    def resolved_database_url(self) -> str:
        """Return async database URL, falling back to local SQLite in dev/test."""
        if self.database_url:
            return self.database_url
        if self.is_production:
            raise RuntimeError("DATABASE_URL must be configured in production")
        data_dir = self.data_dir.resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{(data_dir / 'jobagg.local.db').as_posix()}"

    @property
    def resolved_sync_database_url(self) -> str:
        """Synchronous URL used by Alembic."""
        if self.database_url_sync:
            return self.database_url_sync
        url = self.resolved_database_url
        return (
            url.replace("+asyncpg", "+psycopg")
            .replace("+aiosqlite", "")
        )

    @property
    def cors_origins(self) -> list[str]:
        return _split_csv(self.frontend_origins)

    @property
    def catalog_urls(self) -> list[str]:
        return _split_csv(self.discovery_catalog_urls)

    @property
    def redis_enabled(self) -> bool:
        return bool(self.redis_url)

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.telegram_session_dir.mkdir(parents=True, exist_ok=True)
        self.telegram_credentials_file.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()

