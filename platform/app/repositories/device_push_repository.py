from __future__ import annotations

import logging
from datetime import datetime

from pymongo.asynchronous.database import AsyncDatabase

from app.models.device_push import DevicePushRecord, PushStatus
from app.repositories.base_repository import BaseRepository

logger = logging.getLogger(__name__)


class DevicePushRepository(BaseRepository):
    COLLECTION = "devicePushes"

    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db[self.COLLECTION]

    @classmethod
    async def ensure_indexes(cls, db: AsyncDatabase) -> None:
        await db[cls.COLLECTION].create_index([("source_id", 1), ("tenant_id", 1)], unique=True)

    async def insert_if_absent(self, record: DevicePushRecord) -> DevicePushRecord:
        doc = await self._col.find_one_and_update(
            {"source_id": record.source_id, "tenant_id": record.tenant_id},
            {"$setOnInsert": record.model_dump(exclude={"source_id", "tenant_id"})},
            upsert=True,
            return_document=True,
        )
        return DevicePushRecord.model_validate(doc)

    async def find_by_source_id_and_tenant(self, source_id: str, tenant_id: str) -> DevicePushRecord | None:
        doc = await self._col.find_one({"source_id": source_id, "tenant_id": tenant_id})
        return DevicePushRecord.model_validate(doc) if doc else None

    async def find_success(
        self, tenant_id: str, content_id: str, device_type: str, device_id: str
    ) -> DevicePushRecord | None:
        doc = await self._col.find_one(
            {
                "tenant_id": tenant_id,
                "content_id": content_id,
                "device_type": device_type,
                "device_id": device_id,
                "status": "SUCCESS",
            }
        )
        return DevicePushRecord.model_validate(doc) if doc else None

    async def find_by_source_id(self, source_id: str) -> DevicePushRecord | None:
        docs = await self._col.find({"source_id": source_id}).to_list(2)
        if len(docs) > 1:
            logger.error("Callback source_id %s matches more than one tenant; nothing updated", source_id)
        if len(docs) != 1:
            return None
        return DevicePushRecord.model_validate(docs[0])

    async def update_status(
        self, source_id: str, status: PushStatus, synced_at: datetime
    ) -> DevicePushRecord | None:
        docs = await self._col.find({"source_id": source_id}).to_list(2)
        if len(docs) > 1:
            logger.error("Callback source_id %s matches more than one tenant; nothing updated", source_id)
        if len(docs) != 1:
            return None
        doc = await self._col.find_one_and_update(
            {"_id": docs[0]["_id"], "status": "PROCESSING", "synced_at": {"$not": {"$gt": synced_at}}},
            {"$set": {"status": status, "synced_at": synced_at}},
            return_document=True,
        )
        return DevicePushRecord.model_validate(doc or docs[0])
