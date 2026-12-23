from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.platform.settings import get_settings

logger = logging.getLogger(__name__)


class RedisClient:
    def __init__(self, url: str) -> None:
        self._client = aioredis.from_url(url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2)

    async def ping(self) -> None:
        await self._client.ping()

    async def get(self, key: str) -> str | None:
        return await self._client.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._client.set(key, value, ex=ttl_seconds)

    async def get_cached(self, key: str) -> Any:
        try:
            raw = await self.get(key)
        except RedisError:
            logger.warning("cache read failed", exc_info=True)
            return None
        return json.loads(raw) if raw else None

    async def set_cached(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            await self.set(key, json.dumps(value, ensure_ascii=False), ttl_seconds)
        except RedisError:
            logger.warning("cache write failed", exc_info=True)

    async def delete_cached(self, *keys: str) -> None:
        if keys:
            await self._client.delete(*keys)

    async def delete_cached_prefix(self, prefix: str) -> None:
        batch: list[str] = []
        async for key in self._client.scan_iter(match=f"{prefix}*", count=1000):
            batch.append(key)
            if len(batch) == 1000:
                await self.delete_cached(*batch)
                batch = []
        await self.delete_cached(*batch)

    async def close(self) -> None:
        await self._client.aclose()


_client: RedisClient | None = None


async def init_redis() -> None:
    global _client  # noqa: PLW0603

    url = get_settings().redis_url
    try:
        _client = RedisClient(url)
        await _client.ping()
        logger.info("Redis connected")
    except Exception as exc:  # noqa: BLE001
        safe_msg = str(exc).replace(url, "<REDACTED>")
        logger.error("Redis connection failed: %s", safe_msg)
        raise RuntimeError(f"Redis connection failed: {safe_msg}") from exc


async def close_redis() -> None:
    global _client  # noqa: PLW0603

    if _client is not None:
        await _client.close()
        logger.info("Redis connection closed.")
        _client = None


def get_redis_client() -> RedisClient:
    if _client is None:
        raise RuntimeError("Redis not initialised. Ensure init_redis() is called during application startup.")
    return _client
