"""Provider adapter behaviour: GDELT rate limiting & normalization, RSS parsing failures."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.cache import InMemoryCache
from app.config import Settings
from app.providers import gdelt as gdelt_module
from app.providers.base import ProviderContext
from app.providers.gdelt import GdeltProvider
from app.providers.rss import RssProvider
from app.services.query_parser import parse_query


class FakeResponse:
    def __init__(self, status_code: int, text: str = "", content: bytes | None = None):
        self.status_code = status_code
        self.text = text
        self.content = content if content is not None else text.encode("utf-8")


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def get(self, url, **kwargs):
        self.calls += 1
        item = self.responses[min(self.calls - 1, len(self.responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def _settings(**kw) -> Settings:
    base = dict(
        _env_file=None,
        demo_mode=False,
        redis_url="",
        llm_base_url="",
        llm_model="",
        llm_api_key="",
        geocoding_remote_enabled=False,
        enrich_article_metadata=False,
        gdelt_min_interval_seconds=5.0,
        gdelt_retry_on_rate_limit=False,
        gdelt_rate_limit_cooldown_seconds=60,
    )
    base.update(kw)
    return Settings(**base)


@pytest.fixture(autouse=True)
def _reset_gdelt_globals():
    gdelt_module._gdelt_last_request = 0.0
    gdelt_module._gdelt_cooldown_until = 0.0
    yield
    gdelt_module._gdelt_last_request = 0.0
    gdelt_module._gdelt_cooldown_until = 0.0


async def test_gdelt_normalizes_articles_and_filters_invalid_rows():
    payload = {
        "articles": [
            {
                "url": "https://example.com/news/casablanca-tram?utm_source=gdelt",
                "title": "Casablanca tramway extension inaugurated by officials",
                "seendate": "20260615T090000Z",
                "language": "English",
                "sourcecountry": "Morocco",
            },
            {"url": "https://example.com/news/casablanca-tram?utm_source=gdelt", "title": "Duplicate canonical URL", "seendate": "20260615T090000Z"},
            {"url": "https://example.com/news/no-title", "title": "", "seendate": "20260615T090000Z"},
            {"url": "javascript:alert(1)", "title": "Bad scheme", "seendate": "20260615T090000Z"},
            {"url": "https://other.example/world/story", "title": "Another story from the wires", "seendate": "bad-date", "language": "French"},
        ]
    }
    import json

    settings = _settings()
    provider = GdeltProvider(settings)
    client = FakeClient([FakeResponse(200, json.dumps(payload))])
    ctx = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client, cache=InMemoryCache())
    result = await provider.fetch(ctx)
    assert result.ok is True
    assert result.rate_limited is False
    assert client.calls == 1
    assert len(result.articles) == 2
    first = result.articles[0]
    assert first.source_url == "https://example.com/news/casablanca-tram"
    assert "utm_source" not in first.source_url
    assert first.published_at == datetime(2026, 6, 15, 9, 0, tzinfo=timezone.utc)
    assert first.language == "en"
    assert first.provider_location_hint is not None
    assert result.articles[1].language == "fr"
    # Results are cached; a second call does not touch the network.
    cached_client = FakeClient([FakeResponse(500, "should not be called")])
    ctx2 = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=cached_client, cache=ctx.cache)
    result2 = await provider.fetch(ctx2)
    assert result2.cache_hit is True
    assert cached_client.calls == 0
    assert len(result2.articles) == 2


async def test_gdelt_rate_limit_sets_cooldown_and_skips_retry():
    settings = _settings()
    provider = GdeltProvider(settings)
    client = FakeClient([FakeResponse(429, "Please limit requests to one every 5 seconds")])
    ctx = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client, cache=InMemoryCache())
    result = await provider.fetch(ctx)
    assert result.ok is False
    assert result.rate_limited is True
    assert "rate limit" in (result.error or "").lower()
    assert client.calls == 1  # default: no retry
    assert gdelt_module._gdelt_cooldown_until > 0
    # Subsequent calls during the cooldown short-circuit without touching the network.
    client2 = FakeClient([FakeResponse(200, "{}")])
    ctx2 = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client2, cache=InMemoryCache())
    result2 = await provider.fetch(ctx2)
    assert result2.ok is False and result2.rate_limited is True and result2.requests == 0
    assert client2.calls == 0


async def test_gdelt_transport_timeout_is_non_fatal():
    import httpx

    settings = _settings()
    provider = GdeltProvider(settings)
    client = FakeClient([httpx.ReadTimeout("timed out")])
    ctx = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client, cache=InMemoryCache())
    result = await provider.fetch(ctx)
    assert result.ok is False
    assert result.rate_limited is False
    assert "failed" in (result.error or "").lower()


async def test_rss_provider_parses_feed_and_reports_failures(monkeypatch):
    now = datetime.now(timezone.utc) - timedelta(hours=1)
    pub = now.strftime("%a, %d %b %Y %H:%M:%S +0000")
    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Test Publisher</title><link>https://publisher.example</link>
    <item>
      <title>Casablanca tramway extension inaugurated by officials</title>
      <link>https://publisher.example/story/tram?utm_campaign=home</link>
      <description>&lt;p&gt;Officials inaugurated the tramway extension in Casablanca on Monday, adding six new stations to the line.&lt;/p&gt;</description>
      <pubDate>{pub}</pubDate>
    </item>
    <item>
      <title>Rabat parliament approves finance bill after lengthy debate</title>
      <link>https://publisher.example/story/budget</link>
      <description>Lawmakers in Rabat approved the 2026 finance bill on Monday evening.</description>
      <pubDate>{pub}</pubDate>
    </item>
    <item><title>No link item</title><description>ignored</description></item>
    </channel></rss>"""
    settings = _settings()
    provider = RssProvider(settings)
    feed = {
        "id": "test-publisher", "name": "Test Publisher", "url": "https://publisher.example/feed.xml",
        "language": "en", "countries": ["MA"], "regions": [], "scope": "country", "tier": 2,
        "official": False, "category_focus": None, "global_home": False, "state_affiliated": False,
    }
    monkeypatch.setattr(provider, "_select", lambda parsed: [feed])
    client = FakeClient([FakeResponse(200, rss)])
    ctx = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client, cache=InMemoryCache())
    result = await provider.fetch(ctx)
    assert result.ok is True
    assert len(result.articles) == 2
    first = result.articles[0]
    assert first.title.startswith("Casablanca tramway")
    assert first.source_url == "https://publisher.example/story/tram"
    assert first.summary and "six new stations" in first.summary
    assert first.provider == "rss"
    assert first.feed_id == "test-publisher"
    assert first.published_at is not None and first.published_at.tzinfo is not None

    # A failing feed yields a non-fatal provider error.
    client_fail = FakeClient([FakeResponse(503, "unavailable")])
    ctx_fail = ProviderContext(parsed=parse_query("top news today in Morocco"), settings=settings, client=client_fail, cache=InMemoryCache())
    result_fail = await provider.fetch(ctx_fail)
    assert result_fail.ok is False
    assert result_fail.articles == []
    assert "failed" in (result_fail.error or "").lower()
