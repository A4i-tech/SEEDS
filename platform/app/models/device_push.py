from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

PushStatus = Literal["PROCESSING", "SUCCESS", "FAILED"]


class DevicePushRecord(BaseModel):
    source_id: str
    tenant_id: str
    content_id: str
    device_id: str
    device_type: str
    status: PushStatus
    queued_at: datetime
    synced_at: datetime | None = None


class PushTitle(BaseModel):
    english: str


class PushContent(BaseModel):
    language: str
    title: PushTitle
    is_processed: bool = False
    file_url: str = ""


class VembiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class VembiPushRequest(VembiModel):
    device_id: str
    device_type: str
    file_url: str
    language: str
    title: str


class VembiPushReply(VembiModel):
    source_id: str

