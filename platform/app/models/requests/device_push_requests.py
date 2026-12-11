from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.device_push import PushStatus, VembiModel


class DevicePushRequest(BaseModel):
    content_id: str
    device_id: str = Field(min_length=1)
    device_type: str = Field(min_length=1)


class DevicePushCallback(VembiModel):
    source_id: str = Field(min_length=1)
    status: PushStatus
    synced_at: datetime
