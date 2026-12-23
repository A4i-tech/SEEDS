from __future__ import annotations

import httpx

from app.models.device_integration import DeviceIntegration
from app.models.device_push import VembiPushReply, VembiPushRequest
from app.platform.error_handling import ConfigurationError


class VembiClient:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    @classmethod
    def from_integration(cls, integration: DeviceIntegration) -> VembiClient:
        return cls(
            httpx.AsyncClient(
                base_url=integration.base_url,
                headers={"Authorization": f"Bearer {integration.api_key}"},
                timeout=integration.timeout_seconds,
            )
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def push(self, request: VembiPushRequest, idempotency_key: str) -> VembiPushReply:
        response = await self._client.post(
            "/devices/push",
            headers={"Idempotency-Key": idempotency_key},
            json=request.model_dump(by_alias=True),
        )
        response.raise_for_status()
        return VembiPushReply.model_validate(response.json())


_PROVIDERS = {"vembi": VembiClient.from_integration}
_clients: dict[tuple, VembiClient] = {}


def get_push_client(integration: DeviceIntegration) -> VembiClient:
    key = (integration.provider, integration.base_url, integration.api_key, integration.timeout_seconds)
    if key not in _clients:
        if integration.provider not in _PROVIDERS:
            raise ConfigurationError(f"Unknown device push provider: {integration.provider}")
        _clients[key] = _PROVIDERS[integration.provider](integration)
    return _clients[key]
