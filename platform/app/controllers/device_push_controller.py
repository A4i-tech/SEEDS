from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from app.models.requests.device_push_requests import DevicePushRequest
from app.models.responses.device_push import (
    DevicePushResponse,
    DevicePushStatusResponse,
    DeviceTypeResponse,
)
from app.platform.auth.dependencies import require_content_write
from app.services.device_push_service import DevicePushService, get_device_push_service

router = APIRouter(prefix="/devices/push", tags=["Device push"])


@router.get("/integrations", summary="Device types that can receive a push")
async def list_device_types(
    user: Mapping[str, str] = Depends(require_content_write),
    service: DevicePushService = Depends(get_device_push_service),
) -> list[DeviceTypeResponse]:
    return await service.list_device_types()


@router.post("", summary="Send a content item to a device through its integration")
async def push_content(
    body: DevicePushRequest,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    user: Mapping[str, str] = Depends(require_content_write),
    service: DevicePushService = Depends(get_device_push_service),
) -> DevicePushResponse:
    return await service.push(user["tenant_id"], body, idempotency_key)


@router.post("/callback", summary="A device push provider reports the state of a send")
async def push_callback(
    request: Request,
    service: DevicePushService = Depends(get_device_push_service),
) -> DevicePushResponse:
    return await service.apply_callback(await request.body(), request.headers)


@router.get("/{source_id}/status", summary="State of a send as the provider reported it")
async def get_push_status(
    source_id: str,
    user: Mapping[str, str] = Depends(require_content_write),
    service: DevicePushService = Depends(get_device_push_service),
) -> DevicePushStatusResponse:
    return await service.get_status(user["tenant_id"], source_id)
