from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DeviceIntegration(BaseModel):
    device_type: str
    provider: str
    base_url: str
    api_key: str = Field(repr=False)
    accepted_file: Literal["text", "audio"]
    timeout_seconds: float
    enabled: bool
    callback_header: str
    callback_secret: str = Field(repr=False)
