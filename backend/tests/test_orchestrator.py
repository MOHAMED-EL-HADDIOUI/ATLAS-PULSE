"""End-to-end pipeline test with in-process fake providers (no network)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.cache import InMemoryCache
from app.config import Settings, get_settings
from app.database import init_db
from app.providers.base import NewsProvider, NormalizedArticle, ProviderResult
from app.services.geocoder import Geocoder
from app.services.llm import LLMClient
from app.services.orchestrator import TERMINAL_EVENTS, SearchOrchestrator


def _settings() -> Settings:
    base = get_settings()
    return Settings(
        _env_file=None,
        demo_mode=False,
        database_url=base.database_url,
        redis_url="",
        llm_base_url="",
        llm_api_key="",
        llm_model="",
        geocoding_remote_enabled=False,
        enrich_article_metadata=False,
        gdelt_enabled=False,
        rss_enabled=False,
        official_feeds_enabled=False,
        prewarm_global=False,
        log_level="WARNING",
    )


class FakeProvider(NewsProvider):
    def __init__(self, settings: Settings, name: str, label: str, articles: list[NormalizedArticle], delay: float = 0.0, fail: bool = False):
        super().__init__(settings)
        self.name = name
        self.label = label
        self.kind = "rss"
        self._articles = articles
        self._delay = delay
        self._fail = fail

    async def fetch(self, ctx) -> ProviderResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._fail:
            return ProviderResult(provider=self.name, articles=[], ok=False, error="simulated outage", requests=1)
        return ProviderResult(provider=self.name, articles=list(self._articles), ok=True, requests=1)


def _fixture_articles(settings: Settings):
    now = datetime.now(timezone.utc) - timedelta(minutes=25)
    a1 = NormalizedArticle(
        title="Casablanca tramway extension inaugurated by officials",
        original_title="Casablanca tramway extension inaugurated by officials",
        summary="Officials inaugurated the tramway extension in Casablanca on Monday, adding six new stations to the line.",
        source_name="Le Matin", source_url="https://lematin.ma/story/tram-extension",
        provider="wire_a", published_at=now, language="en", publisher_country="MA",
        feed_tier=1, feed_official=False, feed_id="lematin", feed_country="MA",
    )
    a2 = NormalizedArticle(
        title="Central bank keeps key interest rate unchanged",
        original_title="Central bank keeps key interest rate unchanged",
        summary="The monetary authority kept its policy rate unchanged at 2.5 percent, citing stable inflation.",
        source_name="Finance Daily", source_url="https://financedaily.ma/rates",
        provider="wire_a", published_at=now, language="en", publisher_country="MA",
        feed_tier=2, feed_id="findaily", feed_country="MA",
    )
    a3 = NormalizedArticle(
        title="Paris museum reopens after two-year renovation",
        original_title="Paris museum reopens after two-year renovation",
        summary="The museum in Paris reopened its doors on Monday after a long renovation of its galleries.",
        source_name="Paris Wire", source_url="https://pariswire.fr/museum",
        provider="wire_a", published_at=now, language="en", publisher_country="FR",
        feed_tier=2, feed_id="pariswire",
    )
    b1 = NormalizedArticle(
        title="Casablanca tramway extension inaugurated by officials",
        original_title="Casablanca tramway extension inaugurated by officials",
        summary="The new Casablanca tramway extension adds six stations and was inaugurated by officials on Monday.",
        source_name="Morocco Times", source_url="https://moroccotimes.ma/news/tram",
        provider="wire_b", published_at=now + timedelta(minutes=5), language="en", publisher_country="MA",
        feed_tier=2, feed_id="moroccotimes", feed_country="MA",
    )
    b2 = NormalizedArticle(
        title="Rabat parliament approves finance bill after debate",
        original_title="Rabat parliament approves finance bill after debate",
        summary="Lawmakers in Rabat approved the 2026 finance bill on Monday evening after a lengthy debate.",
        source_name="Rabat Post", source_url="https://rabatpost.ma/news/budget",
        provider="wire_b", published_at=now, language="en", publisher_country="MA",
        feed_tier=2, feed_id="rabatpost", feed_country="MA",
    )
    return [a1, a2, a3], [b1, b2]


async def _collect(orch: SearchOrchestrator, search_id: str, timeout: float = 20.0):
    events = []
    async def pump():
        async for ev in orch.bus.subscribe(search_id, heartbeat_seconds=1.0):
            if ev is None:
                continue
            events.append(ev)
            if ev["event"] in TERMINAL_EVENTS:
                break
    await asyncio.wait_for(pump(), timeout=timeout)
    return events


@pytest.fixture
async def orch():
    await init_db()
    settings = _settings()
    o = SearchOrchestrator(settings, InMemoryCache(), Geocoder(settings), LLMClient(settings))
    await o.start()
    yield o
    await o.stop()


async def test_pipeline_events_stories_and_ranking(orch, monkeypatch):
    a, b = _fixture_articles(orch.settings)
    fake_a = FakeProvider(orch.settings, "fake_wire_a", "Fake Wire A", a)
    fake_b = FakeProvider(orch.settings, "fake_wire_b", "Fake Wire B", b)
    monkeypatch.setattr("app.services.orchestrator.active_providers", lambda parsed, settings: [fake_a, fake_b])

    search_id, parsed = await orch.start_search("Top 20 news today in Morocco", force_refresh=True)
    assert parsed["country"] == "MA"
    events = await _collect(orch, search_id)
    names = [e["event"] for e in events]
    for expected in [
        "search_started", "provider_started", "articles_received", "articles_deduplicated",
        "locations_extracted", "geocoding_completed", "stories_ranked", "synthesis_completed", "search_completed",
    ]:
        assert expected in names, f"missing event {expected}: {names}"
    # Ordered pipeline milestones
    milestone_order = ["search_started", "articles_deduplicated", "locations_extracted", "geocoding_completed", "stories_ranked", "synthesis_completed", "search_completed"]
    positions = [names.index(m) for m in milestone_order]
    assert positions == sorted(positions)

    result = await orch.wait_for_search(search_id, timeout=20)
    assert result is not None
    assert result["status"] == "completed"
    assert result["is_demo"] is False
    assert result["cached"] is False
    assert len(result["stories"]) == 2      # Casablanca tram + Rabat budget (Paris is out of scope)
    assert len(result["unlocated_stories"]) == 1  # central bank story has no place evidence
    assert all("Paris" not in s["title"] for s in result["stories"] + result["unlocated_stories"])

    top = result["stories"][0]
    assert "Casablanca tramway" in top["title"]
    assert top["location"]["name"] == "Casablanca"
    assert top["location"]["country_code"] == "MA"
    assert top["location"]["precision"] in ("city", "district", "venue")
    assert abs(top["location"]["latitude"] - 33.57) < 0.3
    assert top["source_count"] == 2
    assert top["verification_status"] == "corroborated"
    assert 0 < top["importance_score"] <= 100
    assert top["importance_breakdown"]["methodology_version"]
    assert 800 <= top["source_url"].find("tram") or "lematin" in top["source_url"] or "moroccotimes" in top["source_url"]

    rabat = next(s for s in result["stories"] if "Rabat" in s["title"])
    assert rabat["location"]["name"] == "Rabat"
    assert rabat["verification_status"] == "unverified"

    unlocated = result["unlocated_stories"][0]
    assert unlocated["location"] is None
    assert unlocated["verification_status"] == "unverified"

    stats = result["statistics"]
    assert stats["total_stories"] == 3
    assert stats["located_stories"] == 2
    assert stats["unlocated_stories"] == 1
    assert stats["source_diversity"]["distinct_domains"] == 4
    assert stats["corroborated_stories"] >= 1
    assert result["timeline"]["points"]
    assert sum(p["count"] for p in result["timeline"]["points"]) >= 2
    assert result["brief"]["text"]
    assert result["synthesis"]["method"] == "extractive"
    assert top["ai_summary"]["method"] in ("extractive", "headline_only")
    assert result["disclaimer"]

    # Provider summaries reflect both providers.
    assert {p["name"] for p in result["providers"]} == {"fake_wire_a", "fake_wire_b"}
    assert all(p["ok"] for p in result["providers"])

    # Second identical search is served from the result cache.
    search_id2, _ = await orch.start_search("Top 20 news today in Morocco")
    events2 = await _collect(orch, search_id2)
    result2 = await orch.wait_for_search(search_id2, timeout=20)
    assert "search_completed" in [e["event"] for e in events2]
    assert result2 is not None and result2["cached"] is True
    assert len(result2["stories"]) == len(result["stories"])


async def test_pipeline_degrades_gracefully_when_a_provider_fails(orch, monkeypatch):
    a, _ = _fixture_articles(orch.settings)
    good = FakeProvider(orch.settings, "good_wire", "Good Wire", a[:1])
    bad = FakeProvider(orch.settings, "bad_wire", "Bad Wire", [], fail=True)
    monkeypatch.setattr("app.services.orchestrator.active_providers", lambda parsed, settings: [good, bad])
    search_id, _ = await orch.start_search("Top 20 news this week in Morocco", force_refresh=True)
    events = await _collect(orch, search_id)
    assert events[-1]["event"] == "search_completed"
    result = await orch.wait_for_search(search_id, timeout=20)
    assert result["status"] == "completed"
    by_name = {p["name"]: p for p in result["providers"]}
    assert by_name["good_wire"]["ok"] is True
    assert by_name["bad_wire"]["ok"] is False
    assert "simulated outage" in (by_name["bad_wire"]["error"] or "")
    assert any("Casablanca tramway" in s["title"] for s in result["stories"])


async def test_cancelling_an_inflight_search_stops_it(orch, monkeypatch):
    slow = FakeProvider(orch.settings, "slow_wire", "Slow Wire", [], delay=10.0)
    monkeypatch.setattr("app.services.orchestrator.active_providers", lambda parsed, settings: [slow])
    search_id, _ = await orch.start_search("Top 20 news today in Morocco", force_refresh=True)
    # Wait until the provider has started.
    deadline = asyncio.get_event_loop().time() + 5
    while asyncio.get_event_loop().time() < deadline:
        ch = orch.bus.get(search_id)
        if ch and any(e["event"] == "provider_started" for e in ch.events):
            break
        await asyncio.sleep(0.05)
    cancelled = await orch.cancel_search(search_id)
    assert cancelled is True
    channel = orch.bus.get(search_id)
    assert channel is not None and channel.done is True
    assert any(e["event"] == "search_cancelled" for e in channel.events)
