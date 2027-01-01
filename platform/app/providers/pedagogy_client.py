from __future__ import annotations

import logging
from collections.abc import Mapping

import httpx

from app.platform.error_handling import ServiceUnavailableError
from app.platform.settings import get_settings

logger = logging.getLogger(__name__)

_UNAVAILABLE = "The chapter list is not available now. You can still upload, and set the chapter later."


async def fetch_catalog(path: str, params: Mapping[str, str]) -> object:
    settings = get_settings()

    if not settings.pedagogy_url:
        raise ServiceUnavailableError(_UNAVAILABLE)

    try:
        async with httpx.AsyncClient(base_url=settings.pedagogy_url, timeout=10.0) as client:
            response = await client.get(
                path, params=params, headers={"Authorization": f"Bearer {settings.pedagogy_token}"}
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("Pedagogy catalog request %s failed: %s", path, exc)
        raise ServiceUnavailableError(_UNAVAILABLE) from exc

    return response.json()
