"""ATLAS PULSE HTTP API routes."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..database import check_db, get_db, get_session_factory
from ..models import Article, Location, Search, Story
from ..providers.registry import build_providers
from ..registry.catalog import (
    categories as category_defs,
    country_brief,
    get_country,
    get_region,
    regions as region_defs,
    load_countries,
)
from ..registry.gazetteer import get_gazetteer
from ..registry.gazetteer import get_gazetteer
from ..services.classifier import matches_categories
from ..services.query_parser import build_structured_query, compute_date_window, parse_query
from ..services.ranking import PRECISION_LABEL
from ..services.stats import build_statistics, build_timeline, story_latest_at
from ..state import AtlasState
from ..text import clean_text, iso_utc, normalize_match, parse_iso_datetime

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["atlas"])

DATE_RANGES = {"now", "today", "yesterday", "last_7_days", "last_30_days"}
SORTS = {"importance", "recency"}


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=400, description="Natural-language news query (EN/FR/AR supported)", examples=["Give me the top news today in Morocco."])
    force_refresh: bool = Field(default=False, description="Bypass the result cache and re-run providers")


class SearchStartedResponse(BaseModel):
    search_id: str
    query: str
    parsed_query: dict[str, Any]
    stream_url: str
    status: str = "queued"


def get_state(request: Request) -> AtlasState:
    state = getattr(request.app.state, "atlas", None)
    if state is None:  # pragma: no cover - misconfiguration guard
        raise HTTPException(status_code=503, detail="ATLAS PULSE state is not initialised")
    return state


def _parse_categories(raw: str | None, extra: list[str] | None = None) -> list[str]:
    if not raw:
        return []
    valid = category_defs()
    out = []
    for part in raw.split(","):
        key = part.strip().lower()
        if key in valid and key != "general" and key not in out:
            out.append(key)
    return out


def _story_public(row: Story) -> dict[str, Any]:
    loc = row.location or None
    return {
        "id": row.id,
        "title": row.title,
        "original_title": row.original_title,
        "language": row.language,
        "category": row.category,
        "category_name": (category_defs().get(row.category) or {}).get("name", row.category.title()),
        "tags": row.tags or [],
        "summary": row.summary,
        "ai_summary": row.ai_summary,
        "summary_method": (row.ai_summary or {}).get("method"),
        "source_name": row.source_name,
        "source_url": row.source_url,
        "source_domain": row.source_domain,
        "image_url": row.image_url,
        "published_at": iso_utc(row.published_at),
        "updated_at": iso_utc(row.updated_at),
        "latest_published_at": iso_utc(row.updated_at or row.published_at),
        "event_at": iso_utc(row.event_at),
        "retrieved_at": iso_utc(row.retrieved_at),
        "country_code": row.country_code,
        "country_name": (get_country(row.country_code) or {}).get("name") if row.country_code else None,
        "location": loc,
        "location_basis": row.location_basis,
        "precision_label": PRECISION_LABEL.get((loc or {}).get("precision", "none"), "Not established"),
        "importance_score": row.importance_score,
        "importance_breakdown": row.importance_breakdown,
        "corroboration_count": row.corroboration_count,
        "source_count": row.source_count,
        "independent_sources": row.independent_sources or [],
        "verification_status": row.verification_status,
        "verification_limitations": row.verification_limitations or [],
        "providers": row.providers or [],
        "is_demo": row.is_demo,
        "published_at_missing": False,
    }


def _story_public_from_result(story: dict[str, Any]) -> dict[str, Any]:
    return story


async def _get_story_row(story_id: str, session: AsyncSession) -> Story:
    row = await session.get(Story, story_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Story '{story_id}' was not found. Run a search first.")
    return row


async def _run_parsed_to_completion(state: AtlasState, parsed: dict[str, Any], *, force_refresh: bool = False, timeout: float | None = None) -> dict[str, Any]:
    orch = state.orchestrator
    search_id, parsed = await orch.start_search(parsed["query"], parsed=parsed, force_refresh=force_refresh)
    wait_timeout = timeout or float(state.settings.search_timeout_seconds) + 12.0
    try:
        result = await orch.wait_for_search(search_id, timeout=wait_timeout)
    except TimeoutError:
        await orch.cancel_search(search_id)
        raise HTTPException(status_code=504, detail="The search took too long to complete. Try a narrower query or refresh later.")
    if result is None:
        channel = orch.bus.get(search_id)
        error = None
        code = None
        if channel:
            for ev in reversed(channel.events):
                if ev.get("event") == "search_error":
                    error = (ev.get("data") or {}).get("error")
                    code = (ev.get("data") or {}).get("code")
                    break
                if ev.get("event") == "search_cancelled":
                    raise HTTPException(status_code=409, detail="Search was cancelled.")
        if error is None:
            # Fall back to persisted error.
            factory = get_session_factory(state.settings)
            async with factory() as session:
                row = await session.get(Search, search_id)
                if row and row.result:
                    return row.result
                error = (row.error if row else None) or "Search failed before producing results."
        raise HTTPException(status_code=502, detail={"message": error, "code": code, "search_id": search_id})
    return result


# ── health / config ───────────────────────────────────────────────────────────
@router.get("/health", summary="Service health and capabilities")
async def health(request: Request) -> dict[str, Any]:
    state = get_state(request)
    settings = state.settings
    db_ok = await check_db()
    cache_ok = await state.cache.ping()
    try:
        gz = get_gazetteer()
        gz_stats = {"loaded": True, "cities": len(gz.cities), "admin1_regions": len(gz.admin1), "aliases": len(gz.place_index)}
    except Exception as exc:
        gz_stats = {"loaded": False, "error": str(exc)[:120]}
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "time_utc": iso_utc(datetime.now(timezone.utc)),
        "started_at": iso_utc(state.started_at),
        "demo_mode": settings.demo_mode,
        "capabilities": {
            "database": {"backend": "postgresql+postgis" if settings.is_postgres else "sqlite", "connected": db_ok},
            "cache": {"backend": state.cache.backend, "connected": cache_ok},
            "llm": {"configured": state.llm.configured, "model": settings.llm_model or None, "synthesis_mode": "llm" if state.llm.configured else "extractive"},
            "geocoder": {"primary": "gazetteer", "remote": "openstreetmap" if state.geocoder.remote_enabled else "disabled", "gazetteer": gz_stats},
            "realtime": "server-sent-events",
            "demo_mode": settings.demo_mode,
            "providers_enabled": [p.name for p in build_providers(settings) if p.enabled],
        },
        "data_policy": {
            "fabricates_news": False,
            "timestamps": "UTC storage; localized display",
            "attribution": "Every story links to its original publisher sources.",
        },
    }


# ── countries ─────────────────────────────────────────────────────────────────
@router.get("/countries", summary="Country registry with live coverage counts")
async def list_countries(
    request: Request,
    region: str | None = Query(default=None, description="Optional macro region key (africa, europe, middle-east, asia, north-america, south-america, oceania)"),
    q: str | None = Query(default=None, max_length=80, description="Filter by name, capital or ISO code"),
    with_stats: bool = Query(default=True),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    state = get_state(request)
    settings = state.settings
    countries = load_countries()
    allowed_codes: set[str] | None = None
    if region:
        rd = get_region(region)
        if not rd:
            raise HTTPException(status_code=404, detail=f"Unknown region '{region}'.")
        allowed_codes = set(rd["country_codes"])
    stats_map: dict[str, dict[str, Any]] = {}
    if with_stats:
        rows = await session.execute(
            select(Story.country_code, func.count(Story.id), func.max(Story.updated_at_db))
            .where(Story.is_demo == settings.demo_mode, Story.country_code.is_not(None))
            .group_by(Story.country_code)
        )
        for code, count, latest in rows.all():
            stats_map[code] = {"story_count": int(count), "latest_story_at": iso_utc(latest)}
    needle = normalize_match(q) if q else ""
    out = []
    for c in countries:
        if allowed_codes is not None and c["code"] not in allowed_codes:
            continue
        if needle:
            hay = " ".join([c["name"], c.get("official_name") or "", c.get("capital") or "", c["code"], c.get("cca3") or ""] + [c["translations"].get(k, "") for k in ("ara", "fra", "eng")])
            if needle not in normalize_match(hay):
                continue
        brief = country_brief(c)
        st = stats_map.get(c["code"], {"story_count": 0, "latest_story_at": None})
        brief["story_count"] = st["story_count"]
        brief["latest_story_at"] = st["latest_story_at"]
        # Ensure flag emoji present even if dataset omitted it.
        out.append(brief)
    region_list = []
    for key, rd in region_defs().items():
        if not rd.get("macro"):
            continue
        region_list.append({
            "key": key, "name": rd["name"], "center": rd["center"], "zoom": rd["zoom"],
            "country_count": len(rd["country_codes"]),
            "story_count": sum(stats_map.get(code, {}).get("story_count", 0) for code in rd["country_codes"]),
        })
    return {"count": len(out), "countries": out, "regions": region_list, "generated_at": iso_utc(datetime.now(timezone.utc))}


@router.get("/countries/{country_code}", summary="Single country profile")
async def get_country_profile(country_code: str, request: Request) -> dict[str, Any]:
    c = get_country(country_code)
    if not c:
        raise HTTPException(status_code=404, detail=f"Unknown country code '{country_code}'.")
    gz = get_gazetteer()
    return {
        "country": country_brief(c),
        "major_cities": gz.major_cities(c["code"], limit=12),
        "registry_aliases": c.get("aliases") or [],
        "language_note": "Multilingual search supports EN / FR / AR queries and all publisher languages via extraction; LTR/RTL content is rendered automatically.",
    }


@router.get("/countries/{country_code}/news", summary="Run or reuse a country/city news search")
async def country_news(
    country_code: str, request: Request,
    date_range: str = Query(default="last_7_days", description="now | today | yesterday | last_7_days | last_30_days"),
    categories: str | None = Query(default=None, description="Comma-separated category keys"),
    city: str | None = Query(default=None, max_length=80, description="Optional city name inside this country"),
    limit: int = Query(default=30, ge=5, le=50),
    sort: str = Query(default="importance"),
    language: str = Query(default="en", description="Output language for AI summaries: en | fr | ar"),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    state = get_state(request)
    c = get_country(country_code)
    if not c:
        raise HTTPException(status_code=404, detail=f"Unknown country code '{country_code}'.")
    if date_range not in DATE_RANGES:
        raise HTTPException(status_code=422, detail=f"date_range must be one of {sorted(DATE_RANGES)}")
    if sort not in SORTS:
        raise HTTPException(status_code=422, detail="sort must be 'importance' or 'recency'")
    city_loc = None
    if city:
        city_loc = state.geocoder.lookup_offline(city, c["code"])
        if not city_loc or city_loc.get("country_code") != c["code"] or city_loc.get("precision") not in ("city", "district"):
            raise HTTPException(status_code=404, detail=f"City '{city}' was not found in the gazetteer for {c['name']}. Try a nearby major city or use natural-language search.")
    parsed = build_structured_query(
        country=c["code"], city_location=city_loc, categories=_parse_categories(categories),
        date_range=date_range, sort=sort, limit=limit, language=language,
    )
    result = await _run_parsed_to_completion(state, parsed, force_refresh=refresh)
    return result


@router.get("/countries/{country_code}/statistics", summary="Country news dashboard statistics from stored retrievals")
async def country_statistics(
    country_code: str, request: Request,
    date_range: str = Query(default="last_7_days"),
    categories: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    state = get_state(request)
    settings = state.settings
    c = get_country(country_code)
    if not c:
        raise HTTPException(status_code=404, detail=f"Unknown country code '{country_code}'.")
    if date_range not in DATE_RANGES:
        raise HTTPException(status_code=422, detail=f"date_range must be one of {sorted(DATE_RANGES)}")
    cats = _parse_categories(categories)
    now = datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(c.get("timezone") or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    start, end = compute_date_window(date_range, now, tz)
    cache_key = f"stats:country:{c['code']}:{date_range}:{','.join(sorted(cats))}:{now.strftime('%Y%m%d%H')}:{int(settings.demo_mode)}"
    cached = await state.cache.get(cache_key)
    if cached:
        return cached
    rows = (await session.execute(
        select(Story).where(
            Story.country_code == c["code"], Story.is_demo == settings.demo_mode,
            Story.published_at >= start, Story.published_at <= end,
        )
    )).scalars().all()
    public_stories = [_story_public(r) for r in rows]
    if cats:
        public_stories = [s for s in public_stories if matches_categories(s["category"], s.get("tags"), cats)]
    story_ids = [s["id"] for s in public_stories]
    article_count = 0
    distinct_articles = 0
    if story_ids:
        count_row = await session.execute(select(func.count(Article.id)).where(Article.story_id.in_(story_ids)))
        article_count = int(count_row.scalar() or 0)
        distinct_row = await session.execute(select(func.count(func.distinct(Article.canonical_url))).where(Article.story_id.in_(story_ids)))
        distinct_articles = int(distinct_row.scalar() or 0)
    stats = build_statistics(public_stories, raw_articles=article_count, unique_articles=distinct_articles, duplicates_removed=max(0, article_count - distinct_articles))
    stats["total_articles"] = article_count
    stats["distinct_articles"] = distinct_articles
    parsed_window = {"date_start": iso_utc(start), "date_end": iso_utc(end), "timezone": c.get("timezone") or "UTC"}
    timeline = build_timeline(public_stories, parsed_window)
    latest_stories = sorted(public_stories, key=lambda s: (story_latest_at(s) or datetime.min.replace(tzinfo=timezone.utc)).timestamp(), reverse=True)[:4]
    major_cities = get_gazetteer().major_cities(c["code"], limit=10)
    result = {
        "country": country_brief(c),
        "date_range": date_range,
        "window": {"start": iso_utc(start), "end": iso_utc(end), "timezone": c.get("timezone") or "UTC"},
        "has_data": len(public_stories) > 0,
        "statistics": stats,
        "total_articles": article_count,
        "distinct_stories": len(public_stories),
        "timeline": timeline,
        "latest_stories": latest_stories,
        "major_cities": major_cities,
        "coverage_note": (
            "Counts are computed only from stored ATLAS PULSE retrievals for the selected window and deduplicated across searches. "
            "They are a sample of retrieved coverage, not a census of all reporting, and zero means no matching story is stored — not that no news exists."
        ),
        "is_demo": settings.demo_mode,
        "generated_at": iso_utc(now),
    }
    await state.cache.set(cache_key, result, ttl=60)
    return result


# ── natural-language search + SSE ─────────────────────────────────────────────
@router.post("/news/search", response_model=SearchStartedResponse, status_code=status.HTTP_202_ACCEPTED, summary="Start a natural-language news search (stream results via SSE)")
async def start_search(payload: SearchRequest, request: Request) -> SearchStartedResponse:
    state = get_state(request)
    query = clean_text(payload.query)
    if not query or len(query) < 2:
        raise HTTPException(status_code=422, detail="Query must contain at least two characters.")
    search_id, parsed = await state.orchestrator.start_search(query, force_refresh=payload.force_refresh)
    return SearchStartedResponse(
        search_id=search_id, query=query, parsed_query=parsed,
        stream_url=f"/api/news/search/{search_id}/stream", status="queued",
    )


@router.get("/news/search/{search_id}", summary="Search status and final result")
async def get_search(search_id: str, request: Request, session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    state = get_state(request)
    row = await session.get(Search, search_id)
    channel = state.orchestrator.bus.get(search_id)
    if row is None and channel is None:
        raise HTTPException(status_code=404, detail="Search not found.")
    current_status = row.status if row else "queued"
    if channel and not channel.done and current_status in ("queued", "running"):
        current_status = "running"
    result = (channel.result if channel and channel.result else None) or (row.result if row else None)
    if result and current_status == "completed":
        return {"search_id": search_id, "status": "completed", "cached": bool(result.get("cached")), "result": result}
    return {
        "search_id": search_id,
        "status": current_status,
        "query": row.query if row else None,
        "parsed_query": row.parsed_query if row else None,
        "error": row.error if row else None,
        "result": result if current_status == "completed" else None,
        "created_at": iso_utc(row.created_at) if row else None,
        "completed_at": iso_utc(row.completed_at) if row else None,
        "duration_ms": row.duration_ms if row else None,
    }


def _sse(envelope: dict[str, Any]) -> str:
    data = json.dumps(envelope.get("data") or {}, ensure_ascii=False, default=str)
    return f"id: {envelope.get('id', '')}\nevent: {envelope.get('event', 'message')}\ndata: {data}\n\n"


def _load_replay_events(row: Search) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for ev in (row.events or []):
        event = ev.get("event")
        data = dict(ev.get("data") or {})
        if event == "search_completed":
            if row.result:
                events.append({"event": "search_completed", "data": row.result})
            continue
        events.append({"event": event or "message", "data": data})
    if row.result:
        events.append({"event": "search_completed", "data": row.result})
    elif not events:
        if row.status == "failed":
            events.append({"event": "search_error", "data": {"error": row.error or "Search failed.", "search_id": row.id}})
        elif row.status == "cancelled":
            events.append({"event": "search_cancelled", "data": {"reason": "client_requested", "search_id": row.id}})
        else:
            events.append({"event": "search_error", "data": {"error": "Search session is no longer active. Please submit the query again.", "search_id": row.id}})
    return events


@router.get("/news/search/{search_id}/stream", summary="Server-Sent Events stream for a search")
async def stream_search(
    search_id: str, request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    last_event: int | None = Query(default=None, alias="last_event_id"),
) -> StreamingResponse:
    state = get_state(request)
    bus = state.orchestrator.bus
    channel = bus.get(search_id)
    if channel is None:
        factory = get_session_factory(state.settings)
        async with factory() as session:
            row = await session.get(Search, search_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Search not found.")
        channel = bus.set_replay(search_id, _load_replay_events(row))
    cursor_floor = 0
    for raw in (last_event_id, str(last_event) if last_event is not None else None):
        if raw and str(raw).isdigit():
            cursor_floor = int(raw)

    async def event_generator():
        try:
            async for env in bus.subscribe(search_id, heartbeat_seconds=10.0):
                if env is None:
                    yield ": keep-alive\n\n"
                    continue
                if int(env.get("id") or 0) <= cursor_floor:
                    continue
                yield _sse(env)
        except asyncio.CancelledError:  # client disconnected
            return
        except Exception as exc:  # pragma: no cover - defensive stream guard
            logger.exception("SSE stream error for %s: %s", search_id, exc)
            yield _sse({"id": 0, "event": "search_error", "data": {"error": "Stream interrupted.", "search_id": search_id}})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream; charset=utf-8",
        },
    )


@router.delete("/news/search/{search_id}", summary="Cancel an in-flight search")
async def cancel_search(search_id: str, request: Request, session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    state = get_state(request)
    channel = state.orchestrator.bus.get(search_id)
    row = await session.get(Search, search_id)
    if channel is None and row is None:
        raise HTTPException(status_code=404, detail="Search not found.")
    if channel is None or channel.done:
        return {"cancelled": False, "search_id": search_id, "status": row.status if row else "completed"}
    cancelled = await state.orchestrator.cancel_search(search_id)
    return {"cancelled": cancelled, "search_id": search_id, "status": "cancelled" if cancelled else "completed"}


# ── global news ───────────────────────────────────────────────────────────────
@router.get("/news/global", summary="Global news overview (cached, same shape as search result)")
async def global_news(
    request: Request,
    date_range: str = Query(default="last_7_days"),
    category: str | None = Query(default=None),
    categories: str | None = Query(default=None),
    limit: int = Query(default=30, ge=5, le=50),
    sort: str = Query(default="importance"),
    language: str = Query(default="en"),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    state = get_state(request)
    if date_range not in DATE_RANGES and date_range != "last_7_days":
        raise HTTPException(status_code=422, detail=f"date_range must be one of {sorted(DATE_RANGES)}")
    if sort not in SORTS:
        raise HTTPException(status_code=422, detail="sort must be 'importance' or 'recency'")
    cats = _parse_categories(categories)
    for single in (category or "").split(","):
        key = single.strip().lower()
        if key in category_defs() and key != "general" and key not in cats:
            cats.append(key)
    parsed = build_structured_query(region=None, categories=cats, date_range=date_range, sort=sort, limit=limit, language=language)
    parsed["target_type"] = "global"
    parsed["is_global"] = True
    return await _run_parsed_to_completion(state, parsed, force_refresh=refresh)


# ── stories ───────────────────────────────────────────────────────────────────
@router.get("/news/{story_id}", summary="Story detail with related coverage")
async def story_detail(story_id: str, request: Request, session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    state = get_state(request)
    row = await _get_story_row(story_id, session)
    story = _story_public(row)
    # Related stories: same location first, then same country+category.
    related_rows: list[Story] = []
    if row.location_id:
        res = await session.execute(
            select(Story).where(Story.id != row.id, Story.location_id == row.location_id, Story.is_demo == row.is_demo)
            .order_by(Story.importance_score.desc()).limit(4)
        )
        related_rows = list(res.scalars().all())
    if len(related_rows) < 4 and row.country_code:
        res = await session.execute(
            select(Story).where(Story.id != row.id, Story.country_code == row.country_code, Story.is_demo == row.is_demo)
            .order_by(Story.importance_score.desc()).limit(8)
        )
        seen = {r.id for r in related_rows}
        for r in res.scalars().all():
            if r.id not in seen and (r.category == row.category or len(related_rows) < 2):
                related_rows.append(r)
                seen.add(r.id)
            if len(related_rows) >= 5:
                break
    loc = row.location
    return {
        "story": story,
        "related_stories": [_story_public(r) for r in related_rows[:4]],
        "map_preview": {
            "latitude": loc.get("latitude") if loc else None,
            "longitude": loc.get("longitude") if loc else None,
            "precision": loc.get("precision") if loc else None,
            "precision_label": PRECISION_LABEL.get((loc or {}).get("precision", "none"), "Not established"),
            "confidence": loc.get("confidence") if loc else None,
            "name": loc.get("name") if loc else None,
            "country_code": loc.get("country_code") if loc else None,
            "reference_note": loc.get("reference_note") if loc else None,
        },
        "source_count": row.source_count,
        "corroboration_count": row.corroboration_count,
        "methodology": {
            "ranking_version": (row.importance_breakdown or {}).get("methodology_version"),
            "verification": "Verification reflects independent-source corroboration in retrieved coverage, not editorial confirmation.",
            "summary_disclaimer": ((row.ai_summary or {}).get("disclaimer")),
        },
    }


@router.get("/news/{story_id}/sources", summary="Source evidence for a story")
async def story_sources(story_id: str, request: Request, session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    row = await _get_story_row(story_id, session)
    res = await session.execute(select(Article).where(Article.story_id == story_id).order_by(Article.published_at.asc()))
    articles = list(res.scalars().all())
    items = []
    for a in articles:
        raw = a.raw or {}
        items.append({
            "id": a.id,
            "title": a.title,
            "source_name": a.source_name,
            "source_domain": a.source_domain,
            "source_url": a.source_url,
            "published_at": iso_utc(a.published_at),
            "published_at_missing": bool(raw.get("published_at_missing") or raw.get("date_note") == "missing_date"),
            "updated_at": iso_utc(a.updated_at),
            "retrieved_at": iso_utc(a.retrieved_at),
            "language": a.language,
            "provider": a.provider,
            "summary": a.summary,
            "is_primary": bool(a.source_url == row.source_url or (a.canonical_url and row.source_url and a.canonical_url == row.source_url)),
            "enrichment": a.enrichment,
            "image_url": a.image_url,
        })
    independent = row.independent_sources or []
    return {
        "story_id": row.id,
        "title": row.title,
        "independent_source_count": len(independent),
        "independent_sources": independent,
        "articles": items,
        "attribution_note": (
            "Each article links directly to its publisher's URL. Articles sharing a domain are one independent source. "
            "Metadata-only enrichment reads standard OpenGraph/description tags and never alters publisher text; excerpts shown are verbatim."
        ),
        "verification_status": row.verification_status,
        "verification_limitations": row.verification_limitations or [],
        "total_articles": len(items),
    }


# ── locations ─────────────────────────────────────────────────────────────────
@router.get("/locations/{location_id}/news", summary="Stories stored for a geocoded location")
async def location_news(
    location_id: str, request: Request,
    date_range: str = Query(default="last_30_days"),
    limit: int = Query(default=20, ge=1, le=50),
    categories: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    state = get_state(request)
    settings = state.settings
    loc = await session.get(Location, location_id)
    if loc is None:
        raise HTTPException(status_code=404, detail=f"Location '{location_id}' has no stored stories yet. Run a search first.")
    if date_range not in DATE_RANGES:
        raise HTTPException(status_code=422, detail=f"date_range must be one of {sorted(DATE_RANGES)}")
    now = datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(loc.timezone or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    start, end = compute_date_window(date_range, now, tz)
    cats = _parse_categories(categories)
    rows = (await session.execute(
        select(Story).where(
            Story.location_id == location_id, Story.is_demo == settings.demo_mode,
            Story.published_at >= start, Story.published_at <= end,
        ).order_by(Story.importance_score.desc()).limit(limit * 2)
    )).scalars().all()
    stories = [_story_public(r) for r in rows]
    if cats:
        stories = [s for s in stories if matches_categories(s["category"], s.get("tags"), cats)]
    stories = stories[:limit]
    stats = build_statistics(stories)
    parsed_w = {"date_start": iso_utc(start), "date_end": iso_utc(end), "timezone": loc.timezone or "UTC"}
    return {
        "location": {
            "id": loc.id, "name": loc.name, "admin1": loc.admin1, "country_code": loc.country_code,
            "country_name": (get_country(loc.country_code) or {}).get("name"),
            "latitude": loc.latitude, "longitude": loc.longitude, "precision": loc.precision,
            "precision_label": PRECISION_LABEL.get(loc.precision, loc.precision), "timezone": loc.timezone,
            "geoname_id": loc.geoname_id, "source": loc.source, "population": loc.population,
        },
        "date_range": date_range,
        "window": {"start": iso_utc(start), "end": iso_utc(end), "timezone": loc.timezone or "UTC"},
        "count": len(stories),
        "stories": stories,
        "statistics": stats,
        "timeline": build_timeline(stories, parsed_w),
        "is_demo": settings.demo_mode,
    }


# ── timeline ──────────────────────────────────────────────────────────────────
@router.get("/timeline", summary="Reporting timeline (hourly/daily buckets)")
async def timeline(
    request: Request,
    search_id: str | None = Query(default=None, description="Return the timeline of a stored search"),
    country: str | None = Query(default=None),
    region: str | None = Query(default=None),
    category: str | None = Query(default=None),
    date_range: str = Query(default="last_7_days"),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    state = get_state(request)
    settings = state.settings
    if search_id:
        row = await session.get(Search, search_id)
        if row is None or not row.result:
            raise HTTPException(status_code=404, detail="Search timeline not found (search missing or still running).")
        return {"timeline": row.result.get("timeline"), "search_id": search_id, "filters": {"search_id": search_id}}
    if date_range not in DATE_RANGES:
        raise HTTPException(status_code=422, detail=f"date_range must be one of {sorted(DATE_RANGES)}")
    now = datetime.now(timezone.utc)
    tz_name = "UTC"
    codes: list[str] | None = None
    if country:
        c = get_country(country)
        if not c:
            raise HTTPException(status_code=404, detail=f"Unknown country '{country}'.")
        codes = [c["code"]]
        tz_name = c.get("timezone") or "UTC"
    elif region:
        rd = get_region(region)
        if not rd:
            raise HTTPException(status_code=404, detail=f"Unknown region '{region}'.")
        codes = list(rd["country_codes"])
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")
    start, end = compute_date_window(date_range, now, tz)
    stmt = select(Story).where(Story.is_demo == settings.demo_mode, Story.published_at >= start, Story.published_at <= end)
    if codes is not None:
        stmt = stmt.where(Story.country_code.in_(codes))
    if category and category in category_defs():
        stmt = stmt.where(Story.category == category)
    rows = (await session.execute(stmt.order_by(Story.published_at.asc()).limit(1000))).scalars().all()
    stories = [_story_public(r) for r in rows]
    parsed_w = {"date_start": iso_utc(start), "date_end": iso_utc(end), "timezone": tz_name}
    result = build_timeline(stories, parsed_w)
    result["counts_by_bucket"] = [
        {"start": p["start"], "count": p["count"], "story_ids": p["story_ids"]} for p in result["points"]
    ]
    return {"timeline": result, "filters": {"country": country, "region": region, "category": category, "date_range": date_range}, "total_stories": len(stories)}


# ── providers ─────────────────────────────────────────────────────────────────
@router.get("/providers/status", summary="Provider health, LLM/geocoder configuration and cache stats")
async def providers_status_endpoint(request: Request) -> dict[str, Any]:
    state = get_state(request)
    data = state.orchestrator.status()
    data["generated_at"] = iso_utc(datetime.now(timezone.utc))
    return data
