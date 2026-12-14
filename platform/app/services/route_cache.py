"""Per-URL cache for GET /translations responses.

A response for (site, route, language) is cached for a fixed TTL. Invalidation is by version
counters instead of key scans: every cache key embeds the site version and the route version, and
bumping either counter makes all older keys unreachable (they simply age out at the TTL).

- bump the route version when a new entry is added for that page or its translations change
- bump the site version when a site-wide rule (override or exclusion) is added, changed or removed

Backend is Redis when REDIS_URL is set (shared by all replicas), otherwise a per-process dict.
A backend failure is logged and treated as a cache miss; it never breaks serving.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Protocol

logger = logging.getLogger(__name__)


class CacheBackend(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def mget(self, keys: list[str]) -> list[str | None]: ...
    async def setex(self, key: str, ttl_seconds: int, value: str) -> None: ...
    async def incr(self, key: str) -> int: ...


class MemoryBackend:
    def __init__(self, clock=time.monotonic) -> None:
        self._data: dict[str, tuple[str, float | None]] = {}
        self._clock = clock

    async def get(self, key: str) -> str | None:
        entry = self._data.get(key)
        if entry is None:
            return None
        value, expires = entry
        if expires is not None and self._clock() >= expires:
            self._data.pop(key, None)
            return None
        return value

    async def mget(self, keys: list[str]) -> list[str | None]:
        return [await self.get(k) for k in keys]

    async def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self._data[key] = (value, self._clock() + ttl_seconds)

    async def incr(self, key: str) -> int:
        current = int((await self.get(key)) or 0) + 1
        self._data[key] = (str(current), None)
        return current


class RedisBackend:
    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis  # type: ignore[import-untyped]

        self._client = aioredis.from_url(url, encoding="utf-8", decode_responses=True, ssl_cert_reqs=None)

    async def get(self, key: str) -> str | None:
        return await self._client.get(key)

    async def mget(self, keys: list[str]) -> list[str | None]:
        return await self._client.mget(keys)

    async def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        await self._client.set(key, value, ex=ttl_seconds)

    async def incr(self, key: str) -> int:
        return int(await self._client.incr(key))


def _route_hash(route: str) -> str:
    return hashlib.sha1(route.encode("utf-8")).hexdigest()[:20]  # noqa: S324 - not security relevant


class RouteCache:
    def __init__(self, backend: CacheBackend, ttl_seconds: int) -> None:
        self._backend = backend
        self._ttl = ttl_seconds

    @staticmethod
    def _site_key(site_id: str) -> str:
        return f"trv:s:{site_id}"

    @staticmethod
    def _route_key(site_id: str, route: str) -> str:
        return f"trv:r:{site_id}:{_route_hash(route)}"

    async def key_for(self, site_id: str, route: str, lang: str) -> str | None:
        """Snapshot of the versions the response will be stored under; None when the backend is down."""
        try:
            sv, rv = await self._backend.mget([self._site_key(site_id), self._route_key(site_id, route)])
        except Exception:
            logger.warning("route cache unavailable (versions)", exc_info=True)
            return None
        return f"trc:{site_id}:{sv or 0}:{rv or 0}:{_route_hash(route)}:{lang}"

    async def get(self, key: str) -> dict[str, str] | None:
        try:
            raw = await self._backend.get(key)
        except Exception:
            logger.warning("route cache unavailable (get)", exc_info=True)
            return None
        return json.loads(raw) if raw is not None else None

    async def put(self, key: str, payload: dict[str, str]) -> None:
        try:
            await self._backend.setex(key, self._ttl, json.dumps(payload, ensure_ascii=False))
        except Exception:
            logger.warning("route cache unavailable (put)", exc_info=True)

    async def invalidate_route(self, site_id: str, route: str) -> None:
        await self._bump(self._route_key(site_id, route))

    async def invalidate_site(self, site_id: str) -> None:
        await self._bump(self._site_key(site_id))

    async def _bump(self, key: str) -> None:
        try:
            await self._backend.incr(key)
        except Exception:
            logger.warning("route cache unavailable (invalidate)", exc_info=True)


_cache: RouteCache | None = None
_cache_built = False


def get_route_cache() -> RouteCache | None:
    """Process-wide cache from settings; None when TRANSLATION_CACHE_TTL_SECONDS is 0."""
    global _cache, _cache_built  # noqa: PLW0603
    if _cache_built:
        return _cache
    from app.platform.settings import get_settings  # noqa: PLC0415

    settings = get_settings()
    ttl = settings.translation_cache_ttl_seconds
    if ttl > 0:
        if settings.redis_url:
            _cache = RouteCache(RedisBackend(settings.redis_url), ttl)
        else:
            logger.warning(
                "REDIS_URL is not set: the translations cache is per process, so with more than one "
                "replica an invalidation only reaches the replica that handled it"
            )
            _cache = RouteCache(MemoryBackend(), ttl)
    _cache_built = True
    return _cache
