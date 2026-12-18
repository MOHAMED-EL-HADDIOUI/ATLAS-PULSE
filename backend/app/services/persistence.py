"""Persistence helpers: upsert searches, stories, articles and locations."""
from __future__ import annotations

import copy
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Article, Location, Search, Story, utcnow
from ..text import normalize_match, parse_iso_datetime, truncate

logger = logging.getLogger(__name__)


def compact_events_for_storage(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep SSE replay history compact in the database (final result holds full payloads)."""
    out: list[dict[str, Any]] = []
    for env in events:
        event = env.get("event")
        data = copy.deepcopy(env.get("data") or {})
        if event == "search_completed":
            data = {"status": "completed", "search_id": data.get("search_id")}
        elif event == "stories_ranked":
            for key in ("stories", "unlocated_stories"):
                items = data.get(key) or []
                data[f"{key}_ids"] = [s.get("id") for s in items]
                data.pop(key, None)
        elif event == "synthesis_completed":
            data["updates"] = []
        out.append({"event": event, "data": data})
    return out


def _dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return parse_iso_datetime(value)
    return None


async def upsert_search_record(
    session: AsyncSession, *, search_id: str, query: str, parsed: dict[str, Any], status: str,
    result: dict[str, Any] | None = None, story_ids: list[str] | None = None,
    events: list[dict[str, Any]] | None = None, error: str | None = None,
    is_demo: bool = False, cached: bool = False, completed: bool = False,
    duration_ms: int | None = None,
) -> Search:
    row = await session.get(Search, search_id)
    if row is None:
        row = Search(id=search_id, query=query, parsed_query=parsed, status=status, created_at=utcnow())
        session.add(row)
    row.query = query
    row.parsed_query = parsed
    row.status = status
    if result is not None:
        row.result = result
    if story_ids is not None:
        row.story_ids = story_ids
    if events is not None:
        # Strip volatile envelope fields to keep stored replay compact.
        row.events = [{"event": e.get("event"), "data": e.get("data")} for e in events]
    if error is not None:
        row.error = error
    row.is_demo = is_demo
    row.cached = cached
    if completed:
        row.completed_at = utcnow()
        row.duration_ms = duration_ms
    return row


async def persist_locations(session: AsyncSession, locations: dict[str, dict[str, Any]]) -> None:
    for loc_id, loc in locations.items():
        if not loc_id or loc.get("latitude") is None or loc.get("longitude") is None:
            continue
        row = await session.get(Location, loc_id)
        if row is None:
            row = Location(id=loc_id, country_code=loc.get("country_code") or "XX")
            session.add(row)
        row.name = loc.get("name") or loc_id
        row.normalized_name = normalize_match(row.name) or row.name.lower()
        row.admin1 = loc.get("admin1")
        row.country_code = loc.get("country_code") or "XX"
        row.latitude = float(loc["latitude"])
        row.longitude = float(loc["longitude"])
        row.precision = loc.get("precision") or "city"
        row.confidence = float(loc.get("confidence") or 0.5)
        row.timezone = loc.get("timezone")
        row.geoname_id = loc.get("geoname_id")
        row.population = loc.get("population")
        row.source = loc.get("source") or "gazetteer"
        row.updated_at = utcnow()


async def persist_stories(session: AsyncSession, stories: list[dict[str, Any]]) -> None:
    for s in stories:
        sid = s["id"]
        row = await session.get(Story, sid)
        if row is None:
            row = Story(id=sid, title=s.get("title") or "", original_title=s.get("original_title") or s.get("title") or "",
                        source_name=s.get("source_name") or "Unknown", source_url=s.get("source_url") or "",
                        published_at=_dt(s.get("published_at")) or utcnow())
            session.add(row)
        loc = s.get("location") or {}
        row.title = s.get("title") or ""
        row.original_title = s.get("original_title") or s.get("title") or ""
        row.language = s.get("language") or "en"
        row.category = s.get("category") or "general"
        row.tags = s.get("tags") or []
        row.summary = s.get("summary")
        row.ai_summary = s.get("ai_summary")
        row.source_name = s.get("source_name") or "Unknown"
        row.source_url = s.get("source_url") or ""
        row.source_domain = s.get("source_domain") or ""
        row.image_url = s.get("image_url")
        row.published_at = _dt(s.get("published_at")) or utcnow()
        row.updated_at = _dt(s.get("updated_at"))
        row.event_at = _dt(s.get("event_at"))
        row.retrieved_at = _dt(s.get("retrieved_at")) or utcnow()
        row.country_code = s.get("country_code")
        row.location_id = loc.get("id")
        row.location_name = loc.get("name")
        row.admin1 = loc.get("admin1")
        row.latitude = loc.get("latitude")
        row.longitude = loc.get("longitude")
        row.precision = loc.get("precision")
        row.location_confidence = loc.get("confidence")
        row.location = s.get("location")
        row.location_basis = s.get("location_basis")
        row.importance_score = float(s.get("importance_score") or 0.0)
        row.importance_breakdown = s.get("importance_breakdown")
        row.corroboration_count = int(s.get("corroboration_count") or 0)
        row.source_count = int(s.get("source_count") or 1)
        row.independent_sources = s.get("independent_sources") or []
        row.verification_status = s.get("verification_status") or "unverified"
        row.verification_limitations = s.get("verification_limitations") or []
        row.providers = s.get("providers") or []
        row.is_demo = bool(s.get("is_demo"))
        row.updated_at_db = utcnow()


async def persist_articles(session: AsyncSession, articles: list[dict[str, Any]]) -> int:
    count = 0
    for a in articles:
        aid = a.get("id")
        if not aid:
            continue
        row = await session.get(Article, aid)
        if row is None:
            row = Article(id=aid, title=a.get("title") or "", original_title=a.get("original_title") or a.get("title") or "",
                          source_name=a.get("source_name") or "Unknown", source_url=a.get("source_url") or "",
                          canonical_url=a.get("canonical_url") or a.get("source_url") or "")
            session.add(row)
        loc = a.get("location") or {}
        row.story_id = a.get("story_id")
        row.title = a.get("title") or ""
        row.original_title = a.get("original_title") or a.get("title") or ""
        row.summary = a.get("summary")
        row.content_excerpt = truncate(a.get("summary"), 900) if a.get("summary") else None
        row.source_name = a.get("source_name") or "Unknown"
        row.source_domain = a.get("source_domain") or ""
        row.source_url = a.get("source_url") or ""
        row.canonical_url = a.get("canonical_url") or a.get("source_url") or ""
        row.image_url = a.get("image_url")
        row.published_at = _dt(a.get("published_at"))
        row.updated_at = _dt(a.get("updated_at"))
        row.event_at = _dt(a.get("event_at"))
        row.retrieved_at = _dt(a.get("retrieved_at")) or utcnow()
        row.language = a.get("language") or "en"
        row.publisher_country = a.get("publisher_country")
        row.country_code = a.get("country_code")
        row.category = a.get("category") or "general"
        row.tags = a.get("tags") or []
        row.location = a.get("location")
        row.location_id = loc.get("id")
        row.latitude = loc.get("latitude")
        row.longitude = loc.get("longitude")
        row.importance_score = float(a.get("importance_score") or 0.0)
        row.corroboration_count = int(a.get("corroboration_count") or 0)
        row.verification_status = a.get("verification_status") or "unverified"
        row.provider = a.get("provider") or "rss"
        row.is_demo = bool(a.get("is_demo"))
        row.search_id = a.get("search_id")
        # Keep raw compact (drop huge helper blobs if any).
        raw = a.get("raw") or {}
        row.raw = {k: raw[k] for k in list(raw.keys())[:20]} if isinstance(raw, dict) else {}
        row.enrichment = a.get("enrichment")
        count += 1
    return count


async def persist_pipeline(
    session: AsyncSession, *, search_id: str, query: str, parsed: dict[str, Any],
    status: str, result: dict[str, Any] | None, stories: list[dict[str, Any]],
    articles: list[dict[str, Any]], events: list[dict[str, Any]] | None,
    is_demo: bool, cached: bool = False, completed: bool = True, duration_ms: int | None = None,
    error: str | None = None,
) -> None:
    """Persist the complete search outcome in a single transaction."""
    locations: dict[str, dict[str, Any]] = {}
    for s in stories:
        loc = s.get("location")
        if loc and loc.get("id"):
            locations[loc["id"]] = loc
    for a in articles:
        loc = a.get("location")
        if loc and loc.get("id") and loc["id"] not in locations:
            locations[loc["id"]] = loc
    await persist_locations(session, locations)
    await persist_stories(session, stories)
    story_ids = [s["id"] for s in stories]
    persisted_ids = set(story_ids)
    # Only articles whose story was persisted may reference it (FK integrity).
    safe_articles: list[dict[str, Any]] = []
    for a in articles:
        if a.get("story_id") and a["story_id"] not in persisted_ids:
            a = dict(a)
            a["story_id"] = None
        a = dict(a)
        a["search_id"] = search_id
        safe_articles.append(a)
    await persist_articles(session, safe_articles)
    await upsert_search_record(
        session, search_id=search_id, query=query, parsed=parsed, status=status, result=result,
        story_ids=story_ids, events=events, error=error, is_demo=is_demo, cached=cached,
        completed=completed, duration_ms=duration_ms,
    )
    await session.commit()
