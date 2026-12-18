from __future__ import annotations

import json
import logging
import time
from typing import Any

from .config import Settings

logger = logging.getLogger(__name__)


class InMemoryCache:
    backend = "memory"

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}
        self.hits = 0
        self.misses = 0

    async def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if not item:
            self.misses += 1
            return None
        expires, raw = item
        if expires < time.monotonic():
            self._store.pop(key, None)
            self.misses += 1
            return None
        self.hits += 1
        try:
            return json.loads(raw)
        except Exception:
            return None

    async def set(self, key: str, value: Any, ttl: int = 300) -> None:
        # Opportunistic pruning keeps the in-process cache bounded.
        if len(self._store) > 2048:
            now = time.monotonic()
            for k in [k for k, (exp, _) in self._store.items() if exp < now][:512]:
                self._store.pop(k, None)
        self._store[key] = (time.monotonic() + ttl, json.dumps(value, ensure_ascii=False, default=str))

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    async def delete_prefix(self, prefix: str) -> int:
        keys = [k for k in self._store if k.startswith(prefix)]
        for k in keys:
            self._store.pop(k, None)
        return len(keys)

    async def close(self) -> None:
        self._store.clear()

    async def ping(self) -> bool:
        return True


class RedisCache:
    backend = "redis"

    def __init__(self, client) -> None:
        self._client = client
        self.hits = 0
        self.misses = 0

    async def get(self, key: str) -> Any | None:
        try:
            raw = await self._client.get(key)
        except Exception as exc:
            logger.debug("redis get failed: %s", exc)
            self.misses += 1
            return None
        if raw is None:
            self.misses += 1
            return None
        self.hits += 1
        try:
            return json.loads(raw)
        except Exception:
            return None

    async def set(self, key: str, value: Any, ttl: int = 300) -> None:
        try:
            await self._client.set(key, json.dumps(value, ensure_ascii=False, default=str), ex=max(1, int(ttl)))
        except Exception as exc:
            logger.debug("redis set failed: %s", exc)

    async def delete(self, key: str) -> None:
        try:
            await self._client.delete(key)
        except Exception:
            pass

    async def delete_prefix(self, prefix: str) -> int:
        deleted = 0
        try:
            async for key in self._client.scan_iter(match=f"{prefix}*", count=200):
                await self._client.delete(key)
                deleted += 1
        except Exception:
            pass
        return deleted

    async def close(self) -> None:
        try:
            await self._client.aclose()
        except Exception:
            pass

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except Exception:
            return False


async def build_cache(settings: Settings) -> InMemoryCache | RedisCache:
    if settings.redis_url.strip():
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(
                settings.redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=2.0,
            )
            await client.ping()
            logger.info("Redis cache connected: %s", settings.redis_url)
            return RedisCache(client)
        except Exception as exc:
            logger.warning("Redis unavailable (%s); using in-process cache", exc)
    return InMemoryCache()
