from __future__ import annotations

from redis.exceptions import ConnectionError as RedisConnectionError

from app.platform.redis_client import RedisClient


class FakeRedis(RedisClient):
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise RedisConnectionError("down")

    async def get(self, key: str) -> str | None:
        self._check()
        return self.data.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._check()
        self.data[key] = value
        self.ttls[key] = ttl_seconds

    async def delete_cached_prefix(self, prefix: str) -> None:
        self._check()
        await self.delete_cached(*[key for key in self.data if key.startswith(prefix)])

    async def delete_cached(self, *keys: str) -> None:
        self._check()
        for key in keys:
            self.data.pop(key, None)
