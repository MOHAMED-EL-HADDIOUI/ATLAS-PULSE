"""ATLAS PULSE FastAPI application entrypoint."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from .api.routes import router as api_router
from .config import get_settings
from .database import dispose_engine, init_db
from .registry.gazetteer import get_gazetteer
from .services.query_parser import build_structured_query
from .state import AtlasState, close_state, create_state

logger = logging.getLogger("atlas")


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s :: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


async def _prewarm_global(state: AtlasState) -> None:
    """Warm the global feed cache and provider caches shortly after startup."""
    try:
        await asyncio.sleep(0.3)
        parsed = build_structured_query(region=None, categories=[], date_range="last_7_days", sort="importance", limit=30, language="en")
        parsed["target_type"] = "global"
        parsed["is_global"] = True
        await state.orchestrator.start_search(parsed["query"], parsed=parsed, force_refresh=False)
        logger.info("Global prewarm search started")
    except asyncio.CancelledError:
        return
    except Exception as exc:
        logger.info("Global prewarm skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Starting %s v%s (%s) demo_mode=%s", settings.app_name, settings.app_version, settings.app_env, settings.demo_mode)
    await init_db(settings)
    state = await create_state(settings)
    app.state.atlas = state
    # Warm the offline gazetteer (prebuilt cache loads in ~1s; raw GeoNames fallback is slower).
    try:
        gz = await asyncio.to_thread(get_gazetteer)
        logger.info("Gazetteer ready: %d cities, %d admin1 regions", len(gz.cities), len(gz.admin1))
    except Exception as exc:
        logger.warning("Gazetteer warmup failed: %s", exc)
    if settings.prewarm_global:
        state.prewarm_task = asyncio.create_task(_prewarm_global(state), name="atlas-prewarm-global")
    try:
        yield
    finally:
        await close_state(state)
        await dispose_engine()
        logger.info("ATLAS PULSE stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="ATLAS PULSE API",
        version=settings.app_version,
        description=(
            "Global geospatial news intelligence API. Natural-language search (EN/FR/AR), provider-independent retrieval "
            "(GDELT, RSS/Atom, official feeds, optional commercial API), evidence-based event geolocation, transparent ranking, "
            "source attribution and optional LLM synthesis streamed over Server-Sent Events.\n\n"
            "**Principles:** never fabricate news, locations, dates or statistics; demo records are always labelled DEMO; "
            "every story links to its original sources."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_tags=[
            {"name": "atlas", "description": "Health, countries, search/SSE, stories, locations, timeline and provider observability."},
        ],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Process-Time-Ms"],
    )

    @app.middleware("http")
    async def observability_middleware(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error on %s %s [req=%s]", request.method, request.url.path, request_id)
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(duration_ms)
        if not request.url.path.startswith(("/api/news/search/",)) or request.url.path.endswith("/stream") is False:
            logger.info("%s %s -> %s (%dms) req=%s", request.method, request.url.path, response.status_code, duration_ms, request_id)
        return response

    app.include_router(api_router)

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(url="/docs")

    @app.get("/healthz", include_in_schema=False)
    async def healthz(request: Request) -> dict[str, Any]:
        return {"status": "ok", "service": "atlas-pulse-api"}

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "error": exc.__class__.__name__})

    return app


app = create_app()
