"""Provider registry: builds the active set of providers for a run."""
from __future__ import annotations

from typing import Any

from ..config import Settings
from .base import NewsProvider
from .commercial import CommercialProvider
from .demo import DemoProvider
from .gdelt import GdeltProvider
from .official import OfficialFeedProvider
from .rss import RssProvider


def build_providers(settings: Settings) -> list[NewsProvider]:
    return [
        GdeltProvider(settings),
        RssProvider(settings),
        OfficialFeedProvider(settings),
        CommercialProvider(settings),
        DemoProvider(settings),
    ]


def active_providers(parsed: dict[str, Any], settings: Settings) -> list[NewsProvider]:
    providers = build_providers(settings)
    if settings.demo_mode:
        return [p for p in providers if p.name == "demo"]
    return [p for p in providers if p.name != "demo" and p.enabled]


def providers_status(settings: Settings, tracker_stats: dict[str, dict[str, Any]], cache: Any = None) -> dict[str, Any]:
    providers = build_providers(settings)
    rows: list[dict[str, Any]] = []
    for p in providers:
        desc = p.describe()
        stat = tracker_stats.get(p.name) or {}
        rows.append({
            **desc,
            "healthy": (stat.get("consecutive_failures", 0) == 0) if stat else None,
            "stats": {
                "runs": stat.get("runs", 0),
                "successes": stat.get("successes", 0),
                "failures": stat.get("failures", 0),
                "articles_total": stat.get("articles_total", 0),
                "requests_total": stat.get("requests_total", 0),
                "last_run_at": stat.get("last_run_at"),
                "last_success_at": stat.get("last_success_at"),
                "last_error": stat.get("last_error"),
                "last_latency_ms": stat.get("last_latency_ms"),
                "last_articles": stat.get("last_articles"),
                "consecutive_failures": stat.get("consecutive_failures", 0),
                "rate_limited": stat.get("rate_limited", False),
            },
        })
    llm = {
        "enabled": settings.llm_configured,
        "provider": "OpenAI-compatible chat completions",
        "model": settings.llm_model or None,
        "base_url": settings.llm_base_url or None,
        "mode": "llm_synthesis" if settings.llm_configured else "deterministic_extractive",
        "note": (
            f"Model calls are selective: up to {settings.llm_max_stories} ranked stories per search."
            if settings.llm_configured
            else "No model configured. Summaries are verbatim source excerpts and a metadata-driven brief; no generative claims are made."
        ),
    }
    return {
        "providers": rows,
        "llm": llm,
        "geocoder": {
            "primary": "GeoNames offline gazetteer (cities15000 + admin-1)",
            "fallback": settings.geocoding_provider,
            "remote_enabled": bool(settings.geocoding_remote_enabled and settings.geocoding_provider == "openstreetmap"),
            "remote_endpoint": settings.nominatim_url,
            "policy": "Remote requests are limited to <= 1/sec and cached; coordinates always come from a geocoder, never from an LLM.",
        },
        "cache": {
            "backend": getattr(cache, "backend", "unknown"),
            "hits": getattr(cache, "hits", 0),
            "misses": getattr(cache, "misses", 0),
        },
        "demo_mode": settings.demo_mode,
    }
