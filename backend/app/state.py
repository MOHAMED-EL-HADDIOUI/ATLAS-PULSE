"""Application state container shared by routes."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .cache import InMemoryCache, RedisCache, build_cache
from .config import Settings, get_settings
from .services.geocoder import Geocoder
from .services.llm import LLMClient
from .services.orchestrator import SearchOrchestrator


@dataclass
class AtlasState:
    settings: Settings
    cache: InMemoryCache | RedisCache
    geocoder: Geocoder
    llm: LLMClient
    orchestrator: SearchOrchestrator
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    prewarm_task: object | None = None


async def create_state(settings: Settings | None = None) -> AtlasState:
    settings = settings or get_settings()
    cache = await build_cache(settings)
    geocoder = Geocoder(settings)
    llm = LLMClient(settings)
    orchestrator = SearchOrchestrator(settings, cache, geocoder, llm)
    await orchestrator.start()
    return AtlasState(settings=settings, cache=cache, geocoder=geocoder, llm=llm, orchestrator=orchestrator)


async def close_state(state: AtlasState) -> None:
    if state.prewarm_task is not None:
        try:
            state.prewarm_task.cancel()
        except Exception:
            pass
    await state.orchestrator.stop()
    await state.cache.close()
