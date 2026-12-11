from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from datetime import UTC, datetime

from fastapi import Depends
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError as PydanticValidationError
from pymongo.asynchronous.database import AsyncDatabase

from app.models.device_push import DevicePushRecord, PushContent, VembiPushRequest
from app.models.requests.device_push_requests import DevicePushCallback, DevicePushRequest
from app.models.responses.device_push import (
    DevicePushDevice,
    DevicePushResponse,
    DevicePushStatusResponse,
    DeviceTypeResponse,
)
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import (
    AppError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.providers.blob_storage import OUTPUT_CONTAINER, get_blob_storage_provider
from app.providers.vembi_client import get_push_client
from app.repositories.content_repository import ContentRepository
from app.repositories.device_integration_repository import DeviceIntegrationRepository
from app.repositories.device_push_repository import DevicePushRepository


class DevicePushService:
    def __init__(self, db: AsyncDatabase) -> None:
        self._content_repo = ContentRepository(db)
        self._push_repo = DevicePushRepository(db)
        self._integration_repo = DeviceIntegrationRepository(db)

    async def push(self, tenant_id: str, body: DevicePushRequest, idempotency_key: str) -> DevicePushResponse:
        integration = await self._integration_repo.find_enabled_by_device_type(body.device_type)
        if not integration:
            raise ValidationError(f"Unknown device type: {body.device_type}")
        doc = await self._content_repo.find_by_id_and_tenant(body.content_id, tenant_id)
        if not doc:
            raise NotFoundError("Content", body.content_id)
        content = PushContent.model_validate(doc)
        if not content.is_processed:
            raise AppError("CONTENT_NOT_PROCESSED", "Content is not processed yet", 409)
        if not content.file_url:
            raise ValidationError("Content has no file")
        file_kind = "text" if content.file_url.lower().endswith(".txt") else "audio"
        if file_kind != integration.accepted_file:
            raise ValidationError(f"{body.device_type} takes {integration.accepted_file} files")
        if await self._push_repo.find_success(tenant_id, body.content_id, body.device_type, body.device_id):
            raise ConflictError("Successful push of this content to this device")
        blob = get_blob_storage_provider()
        try:
            blob.own_blob(content.file_url, OUTPUT_CONTAINER)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        file_url = await blob.get_sas_url_from_blob_url(content.file_url, expiry_hours=1)
        reply = await get_push_client(integration).push(
            VembiPushRequest(
                device_id=body.device_id,
                device_type=body.device_type,
                file_url=file_url,
                language=content.language,
                title=content.title.english,
            ),
            f"{tenant_id}:{idempotency_key}",
        )
        record = await self._push_repo.insert_if_absent(
            DevicePushRecord(
                source_id=reply.source_id,
                tenant_id=tenant_id,
                content_id=body.content_id,
                device_id=body.device_id,
                device_type=body.device_type,
                status="PROCESSING",
                queued_at=datetime.now(UTC),
            )
        )
        return DevicePushResponse(source_id=record.source_id, status=record.status)

    async def list_device_types(self) -> list[DeviceTypeResponse]:
        return [
            DeviceTypeResponse(
                device_type=integration.device_type,
                provider=integration.provider,
                accepted_file=integration.accepted_file,
            )
            for integration in await self._integration_repo.find_enabled()
        ]

    async def get_status(self, tenant_id: str, source_id: str) -> DevicePushStatusResponse:
        record = await self._push_repo.find_by_source_id_and_tenant(source_id, tenant_id)
        if not record:
            raise NotFoundError("Device push", source_id)
        return DevicePushStatusResponse(
            source_id=record.source_id,
            status=record.status,
            last_synced_at=record.synced_at,
            devices=[
                DevicePushDevice(
                    device_type=record.device_type,
                    device_id=record.device_id,
                    status=record.status,
                    queued_at=record.queued_at,
                    synced_at=record.synced_at,
                )
            ],
        )

    async def apply_callback(self, raw_body: bytes, headers: Mapping[str, str]) -> DevicePushResponse:
        try:
            callback = DevicePushCallback.model_validate_json(raw_body)
        except PydanticValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
        stored = await self._push_repo.find_by_source_id(callback.source_id)
        if not stored:
            raise NotFoundError("Device push", callback.source_id)

        integration = await self._integration_repo.find_enabled_by_device_type(stored.device_type)
        if not integration or not integration.callback_secret:
            raise UnauthorizedError("Invalid callback signature")

        provided = headers.get(integration.callback_header)
        expected = "sha256=" + hmac.new(
            integration.callback_secret.encode(), raw_body, hashlib.sha256
        ).hexdigest()
        if not provided or not hmac.compare_digest(provided.encode(), expected.encode()):
            raise UnauthorizedError("Invalid callback signature")

        record = await self._push_repo.update_status(callback.source_id, callback.status, callback.synced_at)
        if not record:
            raise NotFoundError("Device push", callback.source_id)
        return DevicePushResponse(source_id=record.source_id, status=record.status)


def get_device_push_service(db: AsyncDatabase = Depends(get_db)) -> DevicePushService:
    return DevicePushService(db)
