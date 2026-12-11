from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.models.device_push import PushStatus


class DeviceTypeResponse(BaseModel):
    device_type: str
    provider: str
    accepted_file: str


class DevicePushResponse(BaseModel):
    source_id: str
    status: PushStatus


class DevicePushDevice(BaseModel):
    device_type: str
    device_id: str
    status: PushStatus
    queued_at: datetime
    synced_at: datetime | None


class DevicePushStatusResponse(BaseModel):
    source_id: str
    status: PushStatus
    last_synced_at: datetime | None
    devices: list[DevicePushDevice]
