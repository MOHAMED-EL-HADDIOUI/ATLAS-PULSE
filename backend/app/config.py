from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = Path(__file__).resolve().parent / "data"


class Settings(BaseSettings):
    """Runtime configuration. Every external dependency is optional except Python."""

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "ATLAS PULSE"
    app_env: str = "development"
    app_version: str = "1.0.0"
    log_level: str = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"])

    database_url: str = "sqlite+aiosqlite:///./atlas_pulse.db"
    redis_url: str = "redis://localhost:6379/0"

    demo_mode: bool = False
    prewarm_global: bool = False
    global_cache_ttl_seconds: int = 300
    search_cache_ttl_seconds: int = 300
    provider_cache_ttl_seconds: int = 180
    enrich_article_metadata: bool = True
    metadata_enrich_limit: int = 14
    max_articles_per_provider: int = 90
    search_timeout_seconds: float = 75.0

    gdelt_enabled: bool = True
    gdelt_min_interval_seconds: float = 6.0
    gdelt_max_records: int = 75
    gdelt_request_timeout_seconds: float = 12.0
    gdelt_retry_on_rate_limit: bool = False
    gdelt_rate_limit_cooldown_seconds: int = 90
    rss_enabled: bool = True
    rss_max_concurrency: int = 40
    official_feeds_enabled: bool = True
    newsapi_key: str = ""
    newsapi_base_url: str = "https://newsapi.org/v2"
    commercial_enabled: bool = True

    geocoding_provider: str = "openstreetmap"
    geocoding_remote_enabled: bool = True
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "AtlasPulse/1.0 (geospatial news research; contact: local-dev)"
    nominatim_min_interval_seconds: float = 1.1
    geocode_cache_ttl_seconds: int = 604800
    http_timeout_seconds: float = 12.0

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 35.0
    llm_max_stories: int = 8
    llm_extract_limit: int = 10

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        value = (value or "").strip()
        if value.startswith("postgres://"):
            value = value.replace("postgres://", "postgresql+asyncpg://", 1)
        elif value.startswith("postgresql://"):
            value = value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def llm_configured(self) -> bool:
        if not (self.llm_base_url.strip() and self.llm_model.strip()):
            return False
        if self.llm_api_key.strip():
            return True
        lowered = self.llm_base_url.lower()
        return any(host in lowered for host in ("localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal"))

    @property
    def commercial_configured(self) -> bool:
        return bool(self.commercial_enabled and self.newsapi_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
