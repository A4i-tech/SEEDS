from unittest.mock import AsyncMock, patch

import pytest

from app.platform import lifespan


class _Repo:
    ensure_indexes = AsyncMock()


async def test_retries_then_succeeds():
    _Repo.ensure_indexes = AsyncMock(side_effect=[RuntimeError("261"), None])
    with patch.object(lifespan, "get_database"), patch.object(lifespan.asyncio, "sleep", new=AsyncMock()) as sleep:
        await lifespan._ensure_indexes_with_retry(_Repo)
    assert _Repo.ensure_indexes.await_count == 2
    sleep.assert_awaited_once_with(2)


async def test_raises_after_last_attempt():
    _Repo.ensure_indexes = AsyncMock(side_effect=RuntimeError("261"))
    with patch.object(lifespan, "get_database"), patch.object(lifespan.asyncio, "sleep", new=AsyncMock()):
        with pytest.raises(RuntimeError):
            await lifespan._ensure_indexes_with_retry(_Repo)
    assert _Repo.ensure_indexes.await_count == lifespan.INDEX_RETRY_ATTEMPTS
