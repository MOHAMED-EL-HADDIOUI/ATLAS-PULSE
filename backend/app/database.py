from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import Settings, get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_engine_url: str | None = None


def create_engine_for(settings: Settings) -> AsyncEngine:
    kwargs: dict[str, Any] = {"echo": False, "future": True, "pool_pre_ping": True}
    if settings.is_postgres:
        kwargs.update({"pool_size": 8, "max_overflow": 12, "pool_recycle": 1800})
    else:
        kwargs.update({"connect_args": {"timeout": 30}})
    engine = create_async_engine(settings.database_url, **kwargs)
    if not settings.is_postgres:
        @event.listens_for(engine.sync_engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver hook
            try:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
            except Exception:
                pass
    return engine


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    global _engine, _session_factory, _engine_url
    settings = settings or get_settings()
    if _engine is None or _engine_url != settings.database_url:
        _engine = create_engine_for(settings)
        _engine_url = settings.database_url
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    get_engine(settings)
    assert _session_factory is not None
    return _session_factory


async def dispose_engine() -> None:
    global _engine, _session_factory, _engine_url
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
    _engine_url = None


async def init_db(settings: Settings | None = None) -> None:
    """Create tables and, on PostgreSQL, PostGIS extension + GiST geo indexes."""
    settings = settings or get_settings()
    from . import models  # noqa: F401  (register mappers)

    engine = get_engine(settings)
    async with engine.begin() as conn:
        if settings.is_postgres:
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
            except Exception as exc:  # extension may already exist without superuser
                logger.warning("PostGIS extension unavailable: %s", exc)
        await conn.run_sync(Base.metadata.create_all)
        if settings.is_postgres:
            # Geographic GiST expression indexes (used for bounding-box / proximity queries).
            ddl = [
                "CREATE INDEX IF NOT EXISTS ix_stories_geom ON stories USING GIST (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) WHERE latitude IS NOT NULL AND longitude IS NOT NULL",
                "CREATE INDEX IF NOT EXISTS ix_articles_geom ON articles USING GIST (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) WHERE latitude IS NOT NULL AND longitude IS NOT NULL",
                "CREATE INDEX IF NOT EXISTS ix_locations_geom ON locations USING GIST (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326))",
                "CREATE INDEX IF NOT EXISTS ix_stories_fts ON stories USING GIN (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(summary,'')))",
            ]
            for stmt in ddl:
                try:
                    async with conn.begin_nested():
                        await conn.execute(text(stmt))
                except Exception as exc:
                    logger.warning("Index creation skipped (%s): %s", stmt.split(" ON ")[0], exc)


async def get_db() -> AsyncIterator[AsyncSession]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def session_scope() -> AsyncIterator[AsyncSession]:
    """Standalone session context manager for background tasks."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def check_db(engine: AsyncEngine | None = None) -> bool:
    try:
        engine = engine or get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
