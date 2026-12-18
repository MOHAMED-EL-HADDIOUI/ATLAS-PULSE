"""Search orchestrator: providers -> normalization -> dedup -> geolocation -> ranking -> synthesis -> SSE."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator

import httpx

from ..cache import InMemoryCache, RedisCache
from ..config import Settings
from ..database import get_session_factory
from ..models import Search as SearchRow
from ..providers.base import NormalizedArticle, ProviderContext, ProviderResult, ProviderStatusTracker, elapsed_ms, get_status_tracker
from ..providers.demo import DemoProvider
from ..providers.gdelt import GdeltProvider
from ..providers.official import OfficialFeedProvider
from ..providers.registry import active_providers, build_providers, providers_status
from ..providers.rss import RssProvider
from ..registry.catalog import CATEGORY_DEFS, category_name, get_country, get_region
from ..registry.feeds import get_feed, source_profile
from ..text import (
    clean_text,
    detect_language,
    domain_of,
    iso_utc,
    normalize_match,
    parse_iso_datetime,
    stable_id,
    truncate,
)
from .classifier import classify_text, matches_categories
from .dedup import cluster_articles, cluster_sources, deduplicate_articles
from .geocoder import Geocoder
from .llm import LLMClient
from .location_extractor import (
    _PRECISION_RANK,
    better_location,
    extract_location,
    extract_venue_phrases,
    geocode_llm_location,
)
from .metadata import ArticleEnricher
from .persistence import compact_events_for_storage, persist_pipeline, upsert_search_record
from .ranking import (
    METHODOLOGY_VERSION,
    PRECISION_LABEL,
    WEIGHTS,
    in_query_scope,
    score_story,
    story_sort_key,
    target_geo_fit,
    verification_limitations,
    verification_status,
)
from .stats import build_statistics, build_timeline

logger = logging.getLogger(__name__)

TERMINAL_EVENTS = {"search_completed", "search_error", "search_cancelled"}

RESULT_DISCLAIMER = (
    "ATLAS PULSE aggregates publicly available reporting from third-party providers and publisher feeds. "
    "Summaries, locations, ranking indices and corroboration labels are research aids, not editorial verification. "
    "Always consult the linked original sources."
)


class SearchCancelled(Exception):
    pass


class PipelineError(Exception):
    pass


@dataclass
class SearchChannel:
    search_id: str
    events: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    notify: asyncio.Event = field(default_factory=asyncio.Event)
    result: dict[str, Any] | None = None
    created_monotonic: float = field(default_factory=time.monotonic)


class SearchEventBus:
    """In-process pub/sub with replay for SSE consumers and cancellation support."""

    def __init__(self, max_channels: int = 160) -> None:
        self._channels: dict[str, SearchChannel] = {}
        self.max_channels = max_channels

    def create(self, search_id: str) -> SearchChannel:
        if len(self._channels) >= self.max_channels:
            done = sorted((c for c in self._channels.values() if c.done), key=lambda c: c.created_monotonic)
            for c in done[: max(1, len(self._channels) - self.max_channels + 10)]:
                self._channels.pop(c.search_id, None)
        channel = SearchChannel(search_id=search_id)
        self._channels[search_id] = channel
        return channel

    def get(self, search_id: str) -> SearchChannel | None:
        return self._channels.get(search_id)

    def publish(self, search_id: str, event: str, data: dict[str, Any]) -> dict[str, Any]:
        channel = self._channels.get(search_id)
        if channel is None:
            return {}
        payload = dict(data)
        payload.setdefault("search_id", search_id)
        payload.setdefault("emitted_at", iso_utc(datetime.now(timezone.utc)))
        envelope = {"id": len(channel.events) + 1, "event": event, "data": payload}
        channel.events.append(envelope)
        if event in TERMINAL_EVENTS:
            channel.done = True
        channel.notify.set()
        return envelope

    def finish(self, search_id: str, result: dict[str, Any] | None = None) -> None:
        channel = self._channels.get(search_id)
        if channel:
            if result is not None:
                channel.result = result
            channel.done = True
            channel.notify.set()

    def set_replay(self, search_id: str, events: list[dict[str, Any]]) -> SearchChannel:
        """Create a finished channel replaying stored events (used after a restart)."""
        channel = SearchChannel(search_id=search_id)
        for i, ev in enumerate(events):
            data = dict(ev.get("data") or {})
            data.setdefault("search_id", search_id)
            channel.events.append({"id": i + 1, "event": ev.get("event") or "message", "data": data})
        channel.done = True
        channel.notify.set()
        self._channels[search_id] = channel
        return channel

    async def subscribe(self, search_id: str, heartbeat_seconds: float = 10.0) -> AsyncIterator[dict[str, Any] | None]:
        channel = self._channels.get(search_id)
        if channel is None:
            return
        cursor = 0
        while True:
            while cursor < len(channel.events):
                yield channel.events[cursor]
                cursor += 1
            if channel.done and cursor >= len(channel.events):
                break
            channel.notify.clear()
            if cursor < len(channel.events) or channel.done:
                continue
            try:
                await asyncio.wait_for(channel.notify.wait(), timeout=heartbeat_seconds)
            except asyncio.TimeoutError:
                yield None

    def active_count(self) -> int:
        return sum(1 for c in self._channels.values() if not c.done)


PROVIDER_TIMEOUTS = {"gdelt": 15.0, "rss": 18.0, "official": 14.0, "commercial": 14.0, "demo": 5.0}


class SearchOrchestrator:
    def __init__(self, settings: Settings, cache: InMemoryCache | RedisCache, geocoder: Geocoder, llm: LLMClient) -> None:
        self.settings = settings
        self.cache = cache
        self.geocoder = geocoder
        self.llm = llm
        self.bus = SearchEventBus()
        self.tracker: ProviderStatusTracker = get_status_tracker()
        self.enricher = ArticleEnricher(concurrency=8, timeout=3.2)
        self.client: httpx.AsyncClient | None = None
        self._db_lock = asyncio.Lock()

    # ── lifecycle ─────────────────────────────────────────────────────────────
    async def start(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.http_timeout_seconds, connect=8.0),
                follow_redirects=True,
                limits=httpx.Limits(max_connections=80, max_keepalive_connections=24),
                headers={"User-Agent": "AtlasPulse/1.0 (geospatial news intelligence; respectful polling)"},
            )

    async def stop(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None
        for channel in list(self.bus._channels.values()):
            if channel.task and not channel.task.done():
                channel.task.cancel()

    # ── cache keys ────────────────────────────────────────────────────────────
    def result_cache_key(self, parsed: dict[str, Any]) -> str:
        end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
        bucket = end.replace(minute=(end.minute // 15) * 15, second=0, microsecond=0)
        city_loc = parsed.get("city_location") or {}
        basis = {
            "target_type": parsed.get("target_type"),
            "country": parsed.get("country"),
            "region": parsed.get("region"),
            "city": parsed.get("city"),
            "city_id": city_loc.get("id"),
            "categories": sorted(parsed.get("categories") or []),
            "date_range": parsed.get("date_range"),
            "date_start": (parsed.get("date_start") or "")[:13],
            "end_bucket": bucket.isoformat(),
            "sort": parsed.get("sort"),
            "limit": parsed.get("limit"),
            "keywords": sorted(normalize_match(k) for k in (parsed.get("keywords") or [])),
            "output_language": parsed.get("output_language"),
            "demo": bool(self.settings.demo_mode),
            "llm": bool(self.llm.configured and self.settings.llm_model),
        }
        raw = json.dumps(basis, sort_keys=True, ensure_ascii=False)
        return "result:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]

    # ── public API ────────────────────────────────────────────────────────────
    async def start_search(
        self, query: str, *, parsed: dict[str, Any] | None = None, force_refresh: bool = False,
    ) -> tuple[str, dict[str, Any]]:
        assert self.client is not None, "orchestrator not started"
        from .query_parser import parse_query

        parsed = copy.deepcopy(parsed) if parsed is not None else parse_query(query)
        query = parsed.get("query") or query
        search_id = str(uuid.uuid4())
        channel = self.bus.create(search_id)
        # Persist initial queued record (best effort; never blocks the stream).
        try:
            async with self._db_lock:
                factory = get_session_factory()
                async with factory() as session:
                    await upsert_search_record(session, search_id=search_id, query=query, parsed=parsed, status="queued", is_demo=self.settings.demo_mode)
                    await session.commit()
        except Exception as exc:
            logger.warning("Could not persist queued search %s: %s", search_id, exc)
        channel.task = asyncio.create_task(self._run_search(search_id, channel, parsed, force_refresh), name=f"atlas-search-{search_id[:8]}")
        return search_id, parsed

    async def wait_for_search(self, search_id: str, timeout: float | None = None) -> dict[str, Any] | None:
        channel = self.bus.get(search_id)
        timeout = timeout or float(self.settings.search_timeout_seconds) + 10.0
        if channel is None:
            return None
        deadline = time.monotonic() + timeout
        while not channel.done:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Search did not complete in time")
            channel.notify.clear()
            if channel.done:
                break
            try:
                await asyncio.wait_for(channel.notify.wait(), timeout=min(remaining, 2.0))
            except asyncio.TimeoutError:
                # If the task died unexpectedly, stop waiting.
                if channel.task and channel.task.done() and not channel.done:
                    break
        return channel.result

    async def cancel_search(self, search_id: str) -> bool:
        channel = self.bus.get(search_id)
        if channel is None or channel.done:
            return False
        channel.cancel_event.set()
        if channel.task and not channel.task.done():
            # Let the pipeline notice cancellation at the next checkpoint; also nudge
            # providers whose network calls are still in-flight.
            try:
                await asyncio.wait_for(asyncio.shield(channel.task), timeout=1.5)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                pass
        if channel.task and not channel.task.done():
            channel.task.cancel()
            self.bus.publish(search_id, "search_cancelled", {"reason": "client_requested"})
            self.bus.finish(search_id)
            await self._mark_cancelled(search_id, channel)
        return True

    def _check_cancel(self, channel: SearchChannel) -> None:
        if channel.cancel_event.is_set():
            raise SearchCancelled()

    # ── database status helpers ──────────────────────────────────────────────
    async def _set_status(self, search_id: str, status: str, error: str | None = None) -> None:
        try:
            async with self._db_lock:
                factory = get_session_factory()
                async with factory() as session:
                    row = await session.get(SearchRow, search_id)
                    if row is not None:
                        row.status = status
                        if error:
                            row.error = error
                    await session.commit()
        except Exception as exc:
            logger.debug("status update failed: %s", exc)

    async def _mark_cancelled(self, search_id: str, channel: SearchChannel) -> None:
        try:
            async with self._db_lock:
                factory = get_session_factory()
                async with factory() as session:
                    row = await session.get(SearchRow, search_id)
                    if row is not None:
                        row.status = "cancelled"
                        row.completed_at = datetime.now(timezone.utc)
                        row.events = compact_events_for_storage(channel.events)
                    await session.commit()
        except Exception as exc:
            logger.debug("cancel persist failed: %s", exc)

    # ── pipeline ─────────────────────────────────────────────────────────────
    async def _fetch_provider(self, provider, parsed: dict[str, Any], channel: SearchChannel) -> ProviderResult:
        started = time.perf_counter()
        assert self.client is not None
        ctx = ProviderContext(parsed=parsed, settings=self.settings, client=self.client, cache=self.cache, gz=None)
        timeout = PROVIDER_TIMEOUTS.get(provider.name, 20.0)
        if provider.name == "gdelt" and self.settings.gdelt_retry_on_rate_limit:
            timeout = 38.0
        try:
            from ..registry.gazetteer import get_gazetteer

            ctx.gz = await asyncio.to_thread(get_gazetteer)
            result = await asyncio.wait_for(provider.fetch(ctx), timeout=timeout)
            if result.provider != provider.name:
                result.provider = provider.name
            return result
        except asyncio.TimeoutError:
            return ProviderResult(provider=provider.name, ok=False, error=f"{provider.label} timed out after {int(timeout)}s", latency_ms=elapsed_ms(started))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Provider %s crashed", provider.name)
            return ProviderResult(provider=provider.name, ok=False, error=f"{exc.__class__.__name__}: {str(exc)[:160]}", latency_ms=elapsed_ms(started))

    async def _run_search(self, search_id: str, channel: SearchChannel, parsed: dict[str, Any], force_refresh: bool) -> None:
        started = time.perf_counter()
        settings = self.settings
        geo_stats_before = dict(self.geocoder.stats)
        try:
            await self._set_status(search_id, "running")
            self.bus.publish(search_id, "search_started", {
                "query": parsed.get("query"), "parsed_query": parsed, "demo_mode": settings.demo_mode,
                "cached": False, "stages": [
                    "query_parsed", "providers", "deduplicate", "extract_locations",
                    "geocode", "cluster_rank", "synthesize", "complete",
                ],
            })
            self._check_cancel(channel)

            cache_key = self.result_cache_key(parsed)
            if not force_refresh:
                cached = await self.cache.get(cache_key)
                if cached and isinstance(cached.get("result"), dict):
                    await self._replay_cached(search_id, channel, cached, parsed, started)
                    return

            providers = active_providers(parsed, settings)
            if not providers:
                raise PipelineError("No news providers are enabled. Enable GDELT/RSS or set DEMO_MODE=true.")
            for p in providers:
                self.bus.publish(search_id, "provider_started", {"provider": p.name, "label": p.label, "kind": p.kind})

            tasks = {asyncio.create_task(self._fetch_provider(p, parsed, channel)): p for p in providers}
            results: list[ProviderResult] = []
            try:
                pending = set(tasks.keys())
                while pending:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        provider = tasks[task]
                        try:
                            res = task.result()
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            res = ProviderResult(provider=provider.name, ok=False, error=f"{exc.__class__.__name__}: {str(exc)[:160]}")
                        self.tracker.record(res)
                        results.append(res)
                        self.bus.publish(search_id, "articles_received", {
                            "provider": res.provider, "label": provider.label, "count": len(res.articles),
                            "ok": res.ok, "error": res.error, "latency_ms": res.latency_ms, "requests": res.requests,
                            "cache_hit": res.cache_hit, "rate_limited": res.rate_limited,
                            "detail": self._compact_provider_detail(res.detail),
                            "sample_titles": [a.title[:140] for a in res.articles[:3]],
                        })
                    self._check_cancel(channel)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                if any(not t.done() for t in tasks):
                    await asyncio.gather(*tasks, return_exceptions=True)

            provider_order = {p.name: i for i, p in enumerate(providers)}
            results.sort(key=lambda r: provider_order.get(r.provider, 99))
            raw_articles: list[NormalizedArticle] = [a for r in results for a in r.articles]
            raw_returned = len(raw_articles)
            self.bus.publish(search_id, "articles_received", {
                "aggregate": True, "total_raw": raw_returned,
                "providers": [{"provider": r.provider, "count": len(r.articles), "ok": r.ok, "error": r.error} for r in results],
            })
            self._check_cancel(channel)

            # Normalize + classify + time-window filter.
            prepared, date_filtered = self._prepare_articles(raw_articles, parsed)
            # Deduplicate URLs and same-domain copies.
            unique, dedup_stats = await asyncio.to_thread(deduplicate_articles, prepared)
            dedup_stats["unique_count"] = len(unique)
            dedup_stats["raw_count"] = len(prepared)
            dedup_stats["date_filtered_out"] = date_filtered
            dedup_stats["removed"] = len(prepared) - len(unique)
            self.bus.publish(search_id, "articles_deduplicated", {
                "raw_returned_by_providers": raw_returned, "within_time_window": len(prepared),
                "date_filtered_out": date_filtered, **dedup_stats,
            })
            self._check_cancel(channel)

            # Optional OpenGraph metadata reader for excerpt-less discovery articles.
            enrichment_info = {"attempted": 0, "succeeded": 0, "failed": 0}
            if settings.enrich_article_metadata and not settings.demo_mode and unique:
                candidates = [a for a in unique if not a.get("summary")]
                candidates.sort(key=lambda a: (0 if a.get("provider") == "gdelt" else 1, a.get("source_tier") or 3, -self._ts(a.get("published_at"))))
                limit = min(int(settings.metadata_enrich_limit), 12)
                if candidates and limit > 0:
                    enrichment_info = await self.enricher.enrich(candidates[:limit], self.client)
                    enrichment_info["limit"] = limit
            self._check_cancel(channel)

            # Deterministic event-location extraction.
            for art in unique:
                extraction = extract_location(
                    art.get("title"), art.get("summary"), parsed=parsed,
                    provider_hint=art.get("provider_location_hint"),
                    source_name=art.get("source_name"), source_url=art.get("source_url"),
                )
                self._apply_location(art, extraction["location"], extraction["location_basis"])
                art["extraction_diagnostics"] = extraction["diagnostics"]

            # Optional LLM-assisted event-location candidates (validated + geocoded).
            llm_extract_info = {"configured": self.llm.configured, "attempted": 0, "upgraded": 0}
            if self.llm.configured and not settings.demo_mode and unique:
                needs_help = [
                    a for a in unique
                    if not (a.get("location") and a["location"].get("precision") in ("city", "district", "venue"))
                ]
                needs_help.sort(key=lambda a: (a.get("source_tier") or 3, -self._ts(a.get("published_at"))))
                cands = needs_help[: max(0, int(settings.llm_extract_limit))]
                if cands:
                    llm_extract_info["attempted"] = len(cands)
                    items = [{"title": c["title"], "summary": c.get("summary"), "source_name": c.get("source_name"), "published_at": c.get("published_at")} for c in cands]
                    llm_rows = await self.llm.extract_locations(items, parsed=parsed, client=self.client)
                    for i, art in enumerate(cands):
                        row = llm_rows.get(str(i))
                        if not row:
                            continue
                        if row.get("event_date"):
                            try:
                                dt = datetime.strptime(row["event_date"][:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                                art["event_at"] = iso_utc(dt)
                                art["event_date_basis"] = "llm_extraction_from_excerpt"
                            except ValueError:
                                pass
                        mention = row.get("location")
                        if mention:
                            existing = art.get("location") or {}
                            loc = await geocode_llm_location(
                                mention, title=art.get("title"), body=art.get("summary"), parsed=parsed,
                                geocoder=self.geocoder, client=self.client, cache=self.cache,
                                deterministic_city=(existing.get("name") if existing.get("precision") in ("city", "district") else None) or parsed.get("city"),
                                top_explicit_country=(existing.get("country_code") if existing.get("precision") in ("country", "region") else None),
                            )
                            if loc and better_location(loc, existing):
                                basis = (
                                    f"AI-assisted extraction suggested “{mention.get('name')}”, which was verified as a substring of the article text and "
                                    f"resolved by the {loc.get('source')} geocoder to {loc.get('name')} ({loc.get('precision')} precision). Coordinates come from the geocoder, not the model."
                                )
                                self._apply_location(art, loc, basis)
                                llm_extract_info["upgraded"] += 1
                self._check_cancel(channel)

            # Optional deterministic venue upgrade for explicitly named facilities.
            venue_info = {"enabled": self.geocoder.remote_enabled and not settings.demo_mode, "attempted": 0, "upgraded": 0}
            if venue_info["enabled"] and unique:
                budget = 2
                venue_candidates = [
                    a for a in unique
                    if a.get("location") and a["location"].get("precision") == "city" and extract_venue_phrases(a.get("title"), a.get("summary"))
                ]
                venue_candidates.sort(key=lambda a: (a.get("source_tier") or 3, -self._ts(a.get("published_at"))))
                for art in venue_candidates:
                    if budget <= 0:
                        break
                    phrases = extract_venue_phrases(art.get("title"), art.get("summary"))
                    if not phrases:
                        continue
                    phrase = phrases[0]
                    if normalize_match(phrase) == normalize_match(art["location"].get("name")):
                        continue
                    budget -= 1
                    venue_info["attempted"] += 1
                    loc = await self.geocoder.geocode_name(
                        phrase, country_code=art["location"].get("country_code"), city_hint=art["location"].get("name"),
                        precision_hint="venue", client=self.client, cache=self.cache,
                    )
                    if loc and loc.get("precision") == "venue" and loc.get("country_code") == art["location"].get("country_code") and better_location(loc, art["location"]):
                        # For city-targeted searches, the venue must resolve inside that city.
                        if parsed.get("target_type") == "city" and normalize_match(loc.get("city") or "") != normalize_match(parsed.get("city") or ""):
                            continue
                        loc["confidence"] = min(0.84, float(loc.get("confidence") or 0.8))
                        basis = (
                            f"Named venue “{phrase}” explicitly reported in the article was geocoded via {loc.get('source')} to {loc.get('name')} "
                            f"(venue precision, {loc.get('city') or art['location'].get('name')}); coordinates come from the geocoder."
                        )
                        self._apply_location(art, loc, basis)
                        venue_info["upgraded"] += 1
            self._check_cancel(channel)

            # Location diagnostics + SSE events.
            located_articles = [a for a in unique if a.get("location")]
            loc_stats = self._location_stats(unique)
            self.bus.publish(search_id, "locations_extracted", {
                "articles_total": len(unique),
                "located": len(located_articles),
                "unlocated": len(unique) - len(located_articles),
                **loc_stats["counts"],
                "top_countries": loc_stats["top_countries"],
                "top_cities": loc_stats["top_cities"],
                "metadata_enrichment": enrichment_info,
                "llm_extraction": llm_extract_info,
                "venue_upgrade": venue_info,
            })
            self.bus.publish(search_id, "geocoding_completed", {
                "gazetteer_resolved": loc_stats["sources"].get("gazetteer", 0),
                "provider_hint_locations": loc_stats["sources"].get("provider_hint", 0),
                "osm_resolved": loc_stats["sources"].get("openstreetmap", 0),
                "remote_requests": self.geocoder.stats.get("remote_requests", 0) - geo_stats_before.get("remote_requests", 0),
                "remote_cache_hits": self.geocoder.stats.get("cache_hits", 0) - geo_stats_before.get("cache_hits", 0),
                "remote_failures": self.geocoder.stats.get("failed", 0) - geo_stats_before.get("failed", 0),
                "unlocated": len(unique) - len(located_articles),
                "policy": "Gazetteer first; OSM Nominatim fallback <= 1 req/sec; coordinates never generated by an LLM.",
            })
            self._check_cancel(channel)

            # Scope + category filters.
            scope_kept: list[dict[str, Any]] = []
            scope_filtered = 0
            cat_filtered = 0
            for art in unique:
                if not in_query_scope(art, parsed):
                    scope_filtered += 1
                    continue
                if not matches_categories(art.get("category") or "general", art.get("tags") or [], parsed.get("categories")):
                    cat_filtered += 1
                    continue
                scope_kept.append(art)
            diagnostics = {
                "articles_returned_by_providers": raw_returned,
                "within_time_window_before_dedup": len(prepared),
                "date_filtered_out": date_filtered,
                "unique_articles": len(unique),
                "duplicates_removed": dedup_stats.get("removed", 0),
                "scope_filtered_out": scope_filtered,
                "category_filtered_out": cat_filtered,
                "in_scope_articles": len(scope_kept),
                "metadata_enrichment": enrichment_info,
                "llm_extraction": llm_extract_info,
                "venue_upgrade": venue_info,
                "geocoding": loc_stats,
            }

            # Cluster + score.
            clusters = await asyncio.to_thread(cluster_articles, scope_kept)
            stories: list[dict[str, Any]] = []
            for cluster in clusters:
                story = self._build_story(cluster, parsed)
                stories.append(story)
            # Rank and limit: `limit` applies to located stories; unlocated shown separately (capped).
            sorted_all = sorted(stories, key=lambda s: story_sort_key(s, parsed.get("sort", "importance")))
            located = [s for s in sorted_all if s.get("location")]
            unlocated = [s for s in sorted_all if not s.get("location")]
            limit = int(parsed.get("limit") or 20)
            if parsed.get("target_type") == "city":
                unlocated_cap = 0
            elif parsed.get("target_type") == "global":
                unlocated_cap = 6
            else:
                unlocated_cap = min(8, max(4, limit // 4))
            located_sel = located[:limit]
            unlocated_sel = unlocated[:unlocated_cap]
            selected = located_sel + unlocated_sel
            selected_ids = {s["id"] for s in selected}
            selected_set = set(selected_ids)
            # Mark which articles belong to selected stories; others keep story_id for DB but not shown.
            self._prepare_extractive_summaries(selected, scope_kept, parsed)

            # stories_ranked event (pre-synthesis, extractive summaries already present).
            self.bus.publish(search_id, "stories_ranked", {
                "count": len(selected), "located_count": len(located_sel), "unlocated_count": len(unlocated_sel),
                "sort": parsed.get("sort"), "stories": [self.public_story(s) for s in located_sel],
                "unlocated_stories": [self.public_story(s) for s in unlocated_sel],
                "clusters_total_before_limit": len(stories),
            })
            self._check_cancel(channel)

            # Optional AI synthesis for top-ranked stories (selective).
            synthesis_info = {"method": "extractive", "model": None, "stories_synthesized": 0, "stories_total": len(selected)}
            if self.llm.configured and not settings.demo_mode and selected:
                top_for_ai = sorted(selected, key=lambda s: -float(s.get("importance_score") or 0))[: max(0, int(settings.llm_max_stories))]
                records = []
                members_by_story: dict[str, list[dict[str, Any]]] = {}
                for s in top_for_ai:
                    members = [a for a in scope_kept if a.get("story_id") == s["id"]]
                    members_by_story[s["id"]] = members
                    excerpts = []
                    seen = set()
                    for m in sorted(members, key=lambda a: (0 if a.get("id") == s.get("primary_article_id") else 1, a.get("source_tier") or 3)):
                        ex = clean_text(m.get("summary") or "")
                        if ex and normalize_match(ex)[:120] not in seen:
                            seen.add(normalize_match(ex)[:120])
                            excerpts.append({"source": m.get("source_name"), "title": m.get("title"), "excerpt": truncate(ex, 620)})
                        if len(excerpts) >= 3:
                            break
                    records.append({
                        "id": s["id"], "title": s["title"], "source": s["source_name"],
                        "published_at": s.get("published_at"), "location": (s.get("location") or {}).get("name"),
                        "country_code": s.get("country_code"), "excerpts": excerpts,
                    })
                ai_rows = await self.llm.synthesize_stories(records, output_language=parsed.get("output_language") or "en", client=self.client)
                id_map = {s["id"]: s for s in selected}
                for sid, row in ai_rows.items():
                    story = id_map.get(sid)
                    if not story:
                        continue
                    members = members_by_story.get(sid, [])
                    combined_text = " ".join([x.get("excerpt") or "" for x in [
                        {"excerpt": m.get("summary") or ""} for m in members
                    ]])
                    if not story.get("location") or _PRECISION_RANK.get(story["location"].get("precision", ""), 0) < 4:
                        mention = row.get("location_mention")
                        if mention:
                            existing = story.get("location") or {}
                            loc = await geocode_llm_location(
                                mention, title=story.get("title"), body=combined_text, parsed=parsed,
                                geocoder=self.geocoder, client=self.client, cache=self.cache,
                                deterministic_city=existing.get("name") if existing.get("precision") in ("city", "district") else parsed.get("city"),
                                top_explicit_country=existing.get("country_code") or parsed.get("country"),
                            )
                            # Only upgrade to district/venue inside the same target scope.
                            if loc and better_location(loc, existing):
                                if parsed.get("target_type") == "city":
                                    city_ok = (
                                        loc.get("id") == (parsed.get("city_location") or {}).get("id")
                                        or (loc.get("precision") in ("district", "venue") and normalize_match(loc.get("city") or "") == normalize_match(parsed.get("city") or ""))
                                    )
                                    if not city_ok:
                                        loc = None
                                if loc and parsed.get("country") and loc.get("country_code") != parsed.get("country"):
                                    loc = None
                            if loc and better_location(loc, existing) and in_query_scope({"location": loc, "country_code": loc.get("country_code")}, parsed):
                                basis = (
                                    f"AI synthesis highlighted the explicitly named place “{mention.get('name')}”, validated in the source excerpts and resolved by "
                                    f"the {loc.get('source')} geocoder to {loc.get('name')} ({loc.get('precision')} precision). Coordinates come from the geocoder, not the model."
                                )
                                self._apply_story_location(story, loc, basis, members)
                    if row.get("event_date") and not story.get("event_at"):
                        try:
                            story["event_at"] = iso_utc(datetime.strptime(row["event_date"][:10], "%Y-%m-%d").replace(tzinfo=timezone.utc))
                        except ValueError:
                            pass
                    story["ai_summary"] = self._build_ai_summary(story, row, settings.llm_model)
                    synthesis_info["stories_synthesized"] += 1
                if synthesis_info["stories_synthesized"] > 0:
                    synthesis_info["method"] = "llm"
                    synthesis_info["model"] = settings.llm_model
                    # Re-rank because location upgrades may have changed geographic scores.
                    for s in selected:
                        rescored = score_story(s, parsed)
                        s["importance_score"] = rescored["importance_score"]
                        s["importance_breakdown"] = rescored
                        self._sync_member_scores(s, scope_kept)
                    # A story may have moved between located/unlocated after a validated upgrade.
                    located_sel = sorted([s for s in selected if s.get("location")], key=lambda s: story_sort_key(s, parsed.get("sort", "importance")))[:limit]
                    unlocated_sel = sorted([s for s in selected if not s.get("location")], key=lambda s: story_sort_key(s, parsed.get("sort", "importance")))[:unlocated_cap]
                    selected = located_sel + unlocated_sel
                    self._finalize_limitations(selected, scope_kept)
                    strategies = None

            synthesis_info["note"] = (
                f"Selective model synthesis: {synthesis_info['stories_synthesized']} of {len(selected)} stories used the configured LLM; "
                "all others show verbatim publisher excerpts."
                if synthesis_info["method"] == "llm"
                else "No LLM was used. Story summaries are verbatim publisher excerpts (or headline-only records) and the brief is built from retrieval metadata."
            )
            synthesis_info["disclaimer"] = (
                "AI summaries are not independent verification; reported facts and AI inference are labelled separately."
                if synthesis_info["method"] == "llm"
                else "No generative model was used in this search."
            )
            self.bus.publish(search_id, "synthesis_completed", {
                "method": synthesis_info["method"], "model": synthesis_info["model"],
                "stories_synthesized": synthesis_info["stories_synthesized"], "stories_total": len(selected),
                "updates": [
                    {
                        "id": s["id"], "ai_summary": s.get("ai_summary"), "event_at": s.get("event_at"),
                        "location": s.get("location"), "location_basis": s.get("location_basis"),
                        "precision": (s.get("location") or {}).get("precision"),
                        "importance_score": s.get("importance_score"),
                        "verification_limitations": s.get("verification_limitations"),
                    }
                    for s in selected
                ],
                "note": synthesis_info["note"],
            })
            self._check_cancel(channel)

            # Statistics, timeline, brief, result assembly.
            public_located = [self.public_story(s) for s in located_sel]
            public_unlocated = [self.public_story(s) for s in unlocated_sel]
            all_public = public_located + public_unlocated
            stats = build_statistics(
                all_public, raw_articles=len(prepared), unique_articles=len(unique),
                duplicates_removed=dedup_stats.get("removed", 0),
            )
            stats["articles_returned_by_providers"] = raw_returned
            stats["date_filtered_out"] = date_filtered
            stats["scope_filtered_out"] = scope_filtered
            stats["category_filtered_out"] = cat_filtered
            timeline = build_timeline(all_public, parsed)
            provider_summaries = [self._provider_summary(r, next((p for p in providers if p.name == r.provider), None)) for r in results]
            provider_errors = [f"{r.provider}: {r.error}" for r in results if not r.ok and r.error]
            from .summarizer import build_brief

            brief = build_brief(
                stats=stats, parsed=parsed, synthesis_method=synthesis_info["method"], model=synthesis_info["model"],
                providers_ok=sum(1 for r in results if r.ok), providers_total=len(providers),
                provider_errors=provider_errors, is_demo=settings.demo_mode,
            )
            duration_ms = elapsed_ms(started)
            result: dict[str, Any] = {
                "search_id": search_id,
                "query": parsed.get("query"),
                "parsed_query": parsed,
                "status": "completed",
                "generated_at": iso_utc(datetime.now(timezone.utc)),
                "duration_ms": duration_ms,
                "is_demo": bool(settings.demo_mode),
                "cached": False,
                "stories": public_located,
                "unlocated_stories": public_unlocated,
                "statistics": stats,
                "timeline": timeline,
                "brief": brief,
                "providers": provider_summaries,
                "synthesis": synthesis_info,
                "diagnostics": diagnostics,
                "limits": {"located_stories": located_sel.__len__(), "unlocated_stories": unlocated_sel.__len__(), "requested_limit": limit},
                "methodology": {
                    "ranking_version": METHODOLOGY_VERSION,
                    "ranking_weights": WEIGHTS,
                    "ranking_scale": "0–100 importance index; not a truth probability",
                    "verification": "corroborated = 2+ independent publisher domains; official_source = single primary/official source; unverified = single-source reporting",
                    "location_precision_levels": PRECISION_LABEL,
                    "source_tiers": {"1": "Established international / national (weight 1.0)", "2": "Established regional / digital (weight 0.8)", "3": "Unrated / unknown (weight 0.58)"},
                    "summary_methods": {"llm": "configured OpenAI-compatible model", "extractive": "verbatim publisher excerpt", "headline_only": "no feed excerpt available"},
                },
                "disclaimer": RESULT_DISCLAIMER,
            }

            # Persist everything before notifying completion.
            all_story_internal = located_sel + unlocated_sel
            try:
                async with self._db_lock:
                    factory = get_session_factory()
                    async with factory() as session:
                        await persist_pipeline(
                            session, search_id=search_id, query=parsed.get("query") or "", parsed=parsed, status="completed",
                            result=result, stories=[self.public_story(s) for s in all_story_internal], articles=unique,
                            events=channel.events, is_demo=settings.demo_mode, cached=False, completed=True,
                            duration_ms=duration_ms,
                        )
            except Exception as exc:
                logger.exception("Failed to persist search %s: %s", search_id, exc)

            # Publish completion and cache.
            self.bus.publish(search_id, "search_completed", result)
            channel.result = result
            self.bus.finish(search_id, result)
            try:
                cache_events = [{"event": e["event"], "data": e["data"]} for e in channel.events if e["event"] != "search_completed"]
                await self.cache.set(cache_key, {"result": result, "events": cache_events}, ttl=settings.search_cache_ttl_seconds)
                await self.cache.delete_prefix("stats:")
            except Exception as exc:
                logger.debug("cache write failed: %s", exc)

        except SearchCancelled:
            self.bus.publish(search_id, "search_cancelled", {"reason": "client_requested"})
            self.bus.finish(search_id)
            await self._mark_cancelled(search_id, channel)
        except asyncio.CancelledError:
            if not channel.done:
                self.bus.publish(search_id, "search_cancelled", {"reason": "task_cancelled"})
                channel.done = True
                channel.notify.set()
            await self._mark_cancelled(search_id, channel)
        except Exception as exc:
            logger.exception("Search %s failed", search_id)
            message = str(exc) if isinstance(exc, PipelineError) else f"{exc.__class__.__name__}: {exc}"
            payload = {"error": message[:300], "code": "pipeline_error" if isinstance(exc, PipelineError) else "internal_error", "query": parsed.get("query")}
            self.bus.publish(search_id, "search_error", payload)
            self.bus.finish(search_id)
            await self._set_status(search_id, "failed", error=message[:500])

    # ── cache replay ─────────────────────────────────────────────────────────
    async def _replay_cached(self, search_id: str, channel: SearchChannel, cached: dict[str, Any], parsed: dict[str, Any], started: float) -> None:
        now = datetime.now(timezone.utc)
        result = copy.deepcopy(cached["result"])
        result["search_id"] = search_id
        result["cached"] = True
        result["served_at"] = iso_utc(now)
        result["duration_ms"] = elapsed_ms(started)
        stored_events = cached.get("events") or []
        for ev in stored_events:
            if ev.get("event") in TERMINAL_EVENTS:
                continue
            data = copy.deepcopy(ev.get("data") or {})
            data["search_id"] = search_id
            data["cached_replay"] = True
            data.setdefault("emitted_at", iso_utc(now))
            envelope = {"id": len(channel.events) + 1, "event": ev.get("event") or "message", "data": data}
            channel.events.append(envelope)
            channel.notify.set()
        self.bus.publish(search_id, "search_completed", result)
        channel.result = result
        self.bus.finish(search_id, result)
        try:
            async with self._db_lock:
                factory = get_session_factory()
                async with factory() as session:
                    await upsert_search_record(
                        session, search_id=search_id, query=parsed.get("query") or "", parsed=parsed, status="completed",
                        result=result, story_ids=[s["id"] for s in (result.get("stories") or []) + (result.get("unlocated_stories") or [])],
                        events=compact_events_for_storage(channel.events), is_demo=bool(result.get("is_demo")),
                        cached=True, completed=True, duration_ms=result["duration_ms"],
                    )
                    await session.commit()
        except Exception as exc:
            logger.debug("cached replay persist failed: %s", exc)

    # ── article preparation ──────────────────────────────────────────────────
    def _prepare_articles(self, raw_articles: list[NormalizedArticle], parsed: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        date_start = parse_iso_datetime(parsed.get("date_start")) or datetime.now(timezone.utc) - timedelta(days=7)
        date_end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
        now = datetime.now(timezone.utc)
        out: list[dict[str, Any]] = []
        filtered = 0
        for art in raw_articles:
            d = art.to_dict()
            retrieved = parse_iso_datetime(d.get("retrieved_at")) or now
            published = parse_iso_datetime(d.get("published_at"))
            effective = published or retrieved
            if effective < date_start - timedelta(minutes=1) or effective > date_end + timedelta(minutes=30):
                filtered += 1
                continue
            published_missing = published is None
            d["published_at"] = iso_utc(published or retrieved)
            d["published_at_missing"] = published_missing
            if published_missing:
                d.setdefault("raw", {})["published_at_missing"] = True
            d["retrieved_at"] = iso_utc(retrieved)
            d["title"] = clean_text(d.get("title") or "", max_len=400)
            if not d["title"]:
                filtered += 1
                continue
            d["original_title"] = clean_text(d.get("original_title") or d["title"], max_len=400)
            d["summary"] = clean_text(d.get("summary") or "", max_len=900) or None
            d["source_domain"] = domain_of(d.get("source_url"))
            profile = source_profile(d["source_domain"], d.get("source_name"))
            feed = get_feed(d["feed_id"]) if d.get("feed_id") else None
            d["source_tier"] = d.get("feed_tier") or profile["tier"]
            d["source_official"] = bool(d.get("feed_official") or profile["official"])
            d["source_state_affiliated"] = bool(profile.get("state_affiliated"))
            d["source_affiliation_note"] = profile.get("note") or ""
            d["source_tier_label"] = {1: "Established international / national", 2: "Established regional / digital", 3: "Unrated / unknown"}.get(d["source_tier"], "Unrated / unknown")
            focus = (feed or {}).get("category_focus") or d.get("category_hint")
            cls = classify_text(d["title"], d.get("summary"), focus)
            d["category"] = cls["category"]
            d["tags"] = cls["tags"]
            d["category_scores"] = cls["scores"]
            detected_lang = detect_language(f"{d['title']} {d.get('summary') or ''}")
            feed_lang = (d.get("language") or "en")[:8]
            # Trust script detection for Arabic; for EN/FR feeds allow correction
            # when the item text clearly belongs to the other language.
            if detected_lang == "ar":
                d["language"] = "ar"
            elif feed_lang in ("en", "fr", "ar"):
                d["language"] = detected_lang if detected_lang in ("en", "fr", "ar") else feed_lang
            else:
                d["language"] = feed_lang
            if not (d.get("image_url") or "").startswith(("http://", "https://")):
                d["image_url"] = None
            d["alt_sources"] = []
            d["providers_seen"] = [d.get("provider")] if d.get("provider") else []
            d["feed_ids_seen"] = [d["feed_id"]] if d.get("feed_id") else []
            d["search_id"] = None
            out.append(d)
        return out, filtered

    @staticmethod
    def _ts(value: Any) -> float:
        dt = parse_iso_datetime(value) if isinstance(value, str) else (value if isinstance(value, datetime) else None)
        return dt.timestamp() if dt else 0.0

    @staticmethod
    def _apply_location(art: dict[str, Any], location: dict[str, Any] | None, basis: str | None) -> None:
        art["location"] = location
        art["location_basis"] = basis
        if location:
            art["country_code"] = location.get("country_code")
            art["location_id"] = location.get("id")
        else:
            art["country_code"] = None
            art["location_id"] = None

    def _apply_story_location(self, story: dict[str, Any], loc: dict[str, Any], basis: str, members: list[dict[str, Any]]) -> None:
        story["location"] = loc
        story["location_basis"] = basis
        story["country_code"] = loc.get("country_code")
        # Also attach the upgraded location to the primary article so Sources/locations reflect the improvement.
        for m in members:
            if m.get("id") == story.get("primary_article_id"):
                self._apply_location(m, loc, basis)

    # ── location stats ───────────────────────────────────────────────────────
    def _location_stats(self, articles: list[dict[str, Any]]) -> dict[str, Any]:
        precisions: Counter[str] = Counter()
        sources: Counter[str] = Counter()
        countries: Counter[str] = Counter()
        cities: dict[str, dict[str, Any]] = {}
        located = 0
        for a in articles:
            loc = a.get("location")
            if not loc:
                continue
            located += 1
            precisions[loc.get("precision") or "country"] += 1
            src = loc.get("source") or "unknown"
            if src.startswith("gazetteer"):
                sources["gazetteer"] += 1
            elif src.startswith("openstreetmap"):
                sources["openstreetmap"] += 1
            elif src.startswith("provider_query_match"):
                sources["provider_hint"] += 1
            else:
                sources["other"] += 1
            cc = loc.get("country_code")
            if cc:
                countries[cc] += 1
            if loc.get("precision") in ("city", "district", "venue"):
                cid = loc.get("id")
                entry = cities.setdefault(cid, {"id": cid, "name": loc.get("name"), "country_code": cc, "precision": loc.get("precision"), "count": 0, "latitude": loc.get("latitude"), "longitude": loc.get("longitude")})
                entry["count"] += 1
        return {
            "located": located,
            "counts": {
                "by_precision": dict(precisions),
                "city_or_finer": sum(v for k, v in precisions.items() if k in ("city", "district", "venue")),
                "region_precision": precisions.get("region", 0),
                "country_precision": precisions.get("country", 0),
            },
            "sources": dict(sources),
            "top_countries": [{"country_code": k, "count": v} for k, v in countries.most_common(10)],
            "top_cities": sorted(cities.values(), key=lambda x: -x["count"])[:12],
        }

    # ── story construction ───────────────────────────────────────────────────
    def _build_story(self, cluster: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
        members: list[dict[str, Any]] = cluster["members"]
        primary: dict[str, Any] = cluster["primary"]
        story_id = cluster["cluster_id"]
        independent = cluster_sources(members)
        # Normalise cluster source rows and attach state-affiliation info.
        for src in independent:
            profile = source_profile(src.get("domain") or "", src.get("name"))
            src["state_affiliated"] = bool(profile.get("state_affiliated"))
            src["tier_label"] = profile.get("tier_label")
        # Choose the most precise location among members (tie: confidence, then primary).
        best_loc = None
        best_basis = None
        best_key = (-1, -1.0, -1)
        for m in members:
            loc = m.get("location")
            if not loc:
                continue
            key = (_PRECISION_RANK.get(loc.get("precision", ""), 0), float(loc.get("confidence") or 0), 1 if m.get("id") == primary.get("id") else 0)
            if key > best_key:
                best_key, best_loc, best_basis = key, loc, m.get("location_basis")
        # Country fallback consistency: if best location is a city, fine; if cluster has a city and country only, city wins.
        if best_loc and best_loc.get("precision") in ("country", "region"):
            for m in members:
                loc = m.get("location")
                if loc and loc.get("precision") in ("city", "district", "venue") and loc.get("country_code") == best_loc.get("country_code"):
                    if _PRECISION_RANK.get(loc.get("precision", ""), 0) > _PRECISION_RANK.get(best_loc.get("precision", ""), 0):
                        best_loc, best_basis = loc, m.get("location_basis")
        countries = Counter(m.get("country_code") for m in members if m.get("country_code"))
        country_code = (best_loc or {}).get("country_code") or (countries.most_common(1)[0][0] if countries else None)
        # Published / updated / event timestamps.
        pubs = [parse_iso_datetime(m.get("published_at")) for m in members if m.get("published_at")]
        pubs = [p for p in pubs if p]
        first_pub = min(pubs) if pubs else (parse_iso_datetime(primary.get("published_at")) or datetime.now(timezone.utc))
        updates = [parse_iso_datetime(m.get("updated_at")) for m in members if m.get("updated_at")]
        updates = [u for u in updates if u]
        latest_upd = max(updates) if updates else None
        event_dates = [parse_iso_datetime(m.get("event_at")) for m in members if m.get("event_at")]
        event_dates = [e for e in event_dates if e]
        event_at = min(event_dates) if event_dates else None
        retrieved = [parse_iso_datetime(m.get("retrieved_at")) for m in members if m.get("retrieved_at")]
        retrieved = [r for r in retrieved if r]
        tags = []
        for m in members:
            for t in m.get("tags") or []:
                if t not in tags:
                    tags.append(t)
        # Primary category: primary article's, unless a majority of independent sources agree on another.
        cat_votes = Counter(m.get("category") or "general" for m in members)
        category = cat_votes.most_common(1)[0][0] if cat_votes else (primary.get("category") or "general")
        providers = sorted({p for m in members for p in (m.get("providers_seen") or ([m.get("provider")] if m.get("provider") else [])) if p})
        source_count = len({(s.get("domain") or s.get("name")) for s in independent}) or 1
        status = verification_status(source_count, independent)
        verified_count = source_count
        # Summary = primary excerpt or first available.
        summary = primary.get("summary")
        if not summary:
            for m in sorted(members, key=lambda x: x.get("source_tier") or 3):
                if m.get("summary"):
                    summary = m["summary"]
                    break
        image_url = primary.get("image_url") or next((m.get("image_url") for m in members if m.get("image_url")), None)
        story: dict[str, Any] = {
            "id": story_id,
            "title": primary.get("title") or "",
            "original_title": primary.get("original_title") or primary.get("title") or "",
            "language": primary.get("language") or "en",
            "category": category,
            "category_name": category_name(category),
            "tags": tags,
            "summary": summary,
            "ai_summary": None,
            "source_name": primary.get("source_name") or (independent[0]["name"] if independent else "Unknown"),
            "source_url": primary.get("source_url") or "",
            "source_domain": primary.get("source_domain") or "",
            "image_url": image_url,
            "published_at": iso_utc(first_pub),
            "updated_at": iso_utc(latest_upd) if latest_upd and latest_upd > first_pub else None,
            "latest_published_at": iso_utc(max(pubs + updates)) if (pubs or updates) else iso_utc(first_pub),
            "event_at": iso_utc(event_at),
            "retrieved_at": iso_utc(max(retrieved)) if retrieved else iso_utc(datetime.now(timezone.utc)),
            "country_code": country_code,
            "country_name": (get_country(country_code) or {}).get("name") if country_code else None,
            "location": best_loc,
            "location_basis": best_basis,
            "precision_label": PRECISION_LABEL.get((best_loc or {}).get("precision", "none"), "Not established"),
            "importance_score": 0.0,
            "importance_breakdown": {},
            "corroboration_count": source_count,
            "source_count": source_count,
            "independent_sources": independent,
            "verification_status": status,
            "verification_limitations": [],
            "providers": providers,
            "is_demo": bool(any(m.get("is_demo") for m in members)),
            "primary_article_id": primary.get("id"),
            "published_at_missing": any(m.get("published_at_missing") for m in members),
        }
        # Mark members.
        for m in members:
            m["story_id"] = story_id
            m["corroboration_count"] = source_count
            m["verification_status"] = status
        # Ranking.
        scored = score_story(story, parsed)
        story["importance_score"] = scored["importance_score"]
        story["importance_breakdown"] = scored
        self._sync_member_scores(story, members)
        return story

    @staticmethod
    def _sync_member_scores(story: dict[str, Any], members: list[dict[str, Any]]) -> None:
        for m in members:
            if m.get("story_id") == story["id"]:
                m["importance_score"] = story.get("importance_score", 0.0)
                m["corroboration_count"] = story.get("source_count", 1)
                m["verification_status"] = story.get("verification_status", "unverified")

    def _prepare_extractive_summaries(self, stories: list[dict[str, Any]], all_articles: list[dict[str, Any]], parsed: dict[str, Any]) -> None:
        from .summarizer import build_extractive_summary

        by_story: dict[str, list[dict[str, Any]]] = {}
        for a in all_articles:
            sid = a.get("story_id")
            if sid:
                by_story.setdefault(sid, []).append(a)
        for s in stories:
            members = by_story.get(s["id"], [])
            s["ai_summary"] = build_extractive_summary(s, members, parsed)
            s["summary_method"] = s["ai_summary"]["method"]
            s["verification_limitations"] = verification_limitations(
                source_count=s["source_count"], sources=s["independent_sources"], location=s.get("location"),
                status=s["verification_status"], is_demo=s["is_demo"], ai_method=s["ai_summary"]["method"],
            )
        # Attach __members__ temporarily for AI synthesis? Kept externally in orchestrator.

    def _finalize_limitations(self, stories: list[dict[str, Any]], all_articles: list[dict[str, Any]]) -> None:
        for s in stories:
            method = (s.get("ai_summary") or {}).get("method")
            s["summary_method"] = method
            lims = verification_limitations(
                source_count=s["source_count"], sources=s["independent_sources"], location=s.get("location"),
                status=s["verification_status"], is_demo=s["is_demo"], ai_method=method,
            )
            if s.get("published_at_missing"):
                lims.insert(0, "The publisher feed did not provide a publication timestamp; the first-seen retrieval time is used for sorting and timeline placement.")
            if s.get("event_at"):
                lims.append("Reported event date is shown only when established from the retrieved evidence; it is separate from publication time.")
            s["verification_limitations"] = lims

    @staticmethod
    def _build_ai_summary(story: dict[str, Any], row: dict[str, Any], model: str) -> dict[str, Any]:
        from .summarizer import build_ai_summary

        return build_ai_summary(story, row, model)

    def public_story(self, story: dict[str, Any]) -> dict[str, Any]:
        fields = [
            "id", "title", "original_title", "language", "category", "category_name", "tags", "summary", "ai_summary",
            "source_name", "source_url", "source_domain", "image_url", "published_at", "updated_at", "latest_published_at",
            "event_at", "retrieved_at", "country_code", "country_name", "location", "location_basis", "precision_label",
            "importance_score", "importance_breakdown", "corroboration_count", "source_count", "independent_sources",
            "verification_status", "verification_limitations", "providers", "is_demo", "summary_method",
        ]
        out = {k: story.get(k) for k in fields}
        out["published_at_missing"] = bool(story.get("published_at_missing"))
        return out

    @staticmethod
    def _compact_provider_detail(detail: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for k, v in (detail or {}).items():
            if k in ("errors", "top_items"):
                continue
            if isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v
            elif k == "errors_count":
                out[k] = v
        if isinstance((detail or {}).get("errors"), list):
            out["errors_sample"] = detail["errors"][:3]
            out["errors_count"] = len(detail["errors"])
        return out

    def _provider_summary(self, res: ProviderResult, provider: Any) -> dict[str, Any]:
        desc = provider.describe() if provider is not None else {}
        return {
            "name": res.provider, "label": desc.get("label") or res.provider, "kind": desc.get("kind") or "news",
            "ok": res.ok, "count": len(res.articles), "error": res.error, "latency_ms": res.latency_ms,
            "requests": res.requests, "cache_hit": res.cache_hit, "rate_limited": res.rate_limited,
            "detail": self._compact_provider_detail(res.detail),
        }

    # ── observability ────────────────────────────────────────────────────────
    def status(self) -> dict[str, Any]:
        data = providers_status(self.settings, self.tracker.all(), self.cache)
        data["orchestrator"] = {"active_searches": self.bus.active_count(), "recent_channels": len(self.bus._channels)}
        data["geocoder"]["stats"] = dict(self.geocoder.stats)
        return data
