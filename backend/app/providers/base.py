"""Provider abstraction shared by GDELT, RSS, official feeds and commercial APIs."""
from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from ..config import Settings
from ..text import iso_utc


@dataclass
class NormalizedArticle:
    """Provider-independent article object handed to the normalization pipeline."""

    title: str
    source_name: str
    source_url: str
    provider: str
    published_at: datetime | None = None
    updated_at: datetime | None = None
    summary: str | None = None
    original_title: str | None = None
    language: str = "en"
    publisher_country: str | None = None
    category_hint: str | None = None
    image_url: str | None = None
    is_demo: bool = False
    feed_id: str | None = None
    feed_country: str | None = None
    feed_official: bool = False
    feed_tier: int | None = None
    feed_scope: str | None = None
    provider_location_hint: dict[str, Any] | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    id: str | None = None
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "original_title": self.original_title or self.title,
            "summary": self.summary,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "published_at": iso_utc(self.published_at),
            "updated_at": iso_utc(self.updated_at),
            "language": self.language,
            "publisher_country": self.publisher_country,
            "category_hint": self.category_hint,
            "image_url": self.image_url,
            "is_demo": self.is_demo,
            "feed_id": self.feed_id,
            "feed_country": self.feed_country,
            "feed_official": self.feed_official,
            "feed_tier": self.feed_tier,
            "feed_scope": self.feed_scope,
            "provider_location_hint": self.provider_location_hint,
            "provider": self.provider,
            "retrieved_at": iso_utc(self.retrieved_at),
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "NormalizedArticle":
        from ..text import parse_iso_datetime

        return cls(
            id=data.get("id"),
            title=data["title"],
            original_title=data.get("original_title") or data["title"],
            summary=data.get("summary"),
            source_name=data.get("source_name") or "Unknown source",
            source_url=data["source_url"],
            published_at=parse_iso_datetime(data.get("published_at")),
            updated_at=parse_iso_datetime(data.get("updated_at")),
            language=data.get("language") or "en",
            publisher_country=data.get("publisher_country"),
            category_hint=data.get("category_hint"),
            image_url=data.get("image_url"),
            is_demo=bool(data.get("is_demo")),
            feed_id=data.get("feed_id"),
            feed_country=data.get("feed_country"),
            feed_official=bool(data.get("feed_official")),
            feed_tier=data.get("feed_tier"),
            feed_scope=data.get("feed_scope"),
            provider_location_hint=data.get("provider_location_hint"),
            provider=data.get("provider") or "unknown",
            retrieved_at=parse_iso_datetime(data.get("retrieved_at")) or datetime.now(timezone.utc),
            raw=data.get("raw") or {},
        )


@dataclass
class ProviderResult:
    provider: str
    articles: list[NormalizedArticle] = field(default_factory=list)
    ok: bool = True
    error: str | None = None
    latency_ms: int = 0
    requests: int = 0
    cache_hit: bool = False
    rate_limited: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "count": len(self.articles),
            "ok": self.ok,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "requests": self.requests,
            "cache_hit": self.cache_hit,
            "rate_limited": self.rate_limited,
            "detail": self.detail,
        }


@dataclass
class ProviderContext:
    parsed: dict[str, Any]
    settings: Settings
    client: httpx.AsyncClient
    cache: Any
    gz: Any = None


class NewsProvider(abc.ABC):
    name: str = "base"
    label: str = "Base provider"
    kind: str = "news"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return True

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "enabled": self.enabled,
            "requires_key": False,
        }

    @abc.abstractmethod
    async def fetch(self, ctx: ProviderContext) -> ProviderResult:  # pragma: no cover - interface
        raise NotImplementedError


class ProviderStatusTracker:
    """In-process observability for every provider run."""

    def __init__(self) -> None:
        self._stats: dict[str, dict[str, Any]] = {}

    def _entry(self, provider: str) -> dict[str, Any]:
        return self._stats.setdefault(provider, {
            "provider": provider,
            "runs": 0,
            "successes": 0,
            "failures": 0,
            "articles_total": 0,
            "requests_total": 0,
            "last_run_at": None,
            "last_success_at": None,
            "last_error": None,
            "last_latency_ms": None,
            "last_articles": 0,
            "last_detail": {},
            "consecutive_failures": 0,
            "rate_limited": False,
        })

    def record(self, result: ProviderResult) -> None:
        entry = self._entry(result.provider)
        now = datetime.now(timezone.utc)
        entry["runs"] += 1
        entry["last_run_at"] = iso_utc(now)
        entry["last_latency_ms"] = result.latency_ms
        entry["last_articles"] = len(result.articles)
        entry["articles_total"] += len(result.articles)
        entry["requests_total"] += result.requests
        entry["last_detail"] = result.detail or {}
        entry["rate_limited"] = bool(result.rate_limited)
        if result.ok:
            entry["successes"] += 1
            entry["last_success_at"] = iso_utc(now)
            entry["consecutive_failures"] = 0
        else:
            entry["failures"] += 1
            entry["consecutive_failures"] += 1
            entry["last_error"] = result.error

    def get(self, provider: str) -> dict[str, Any]:
        return dict(self._entry(provider))

    def all(self) -> dict[str, dict[str, Any]]:
        return {k: dict(v) for k, v in self._stats.items()}


_status_tracker = ProviderStatusTracker()


def get_status_tracker() -> ProviderStatusTracker:
    return _status_tracker


def elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
