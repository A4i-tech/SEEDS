from __future__ import annotations

from pydantic import BaseModel, Field


class DeviceIntegration(BaseModel):
    device_type: str
    provider: str
    base_url: str
    api_key: str = Field(repr=False)
    timeout_seconds: float
    enabled: bool
