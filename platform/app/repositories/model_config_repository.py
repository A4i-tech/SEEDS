from __future__ import annotations

from datetime import UTC, datetime
from typing import ClassVar

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.models.model_config import ModelConfig, ModelTask, StoredTaskModel
from app.platform.error_handling import NotFoundError


def _oid(config_id: str) -> ObjectId:
    try:
        return ObjectId(config_id)
    except InvalidId as exc:
        raise NotFoundError("Model configuration", config_id) from exc


class ModelConfigRepository:
    COLLECTION_NAME: ClassVar[str] = "textbookModelConfigs"

    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db[self.COLLECTION_NAME]

    @classmethod
    async def ensure_indexes(cls, db: AsyncDatabase) -> None:
        await db[cls.COLLECTION_NAME].create_index(
            [("tenant_id", 1), ("language", 1), ("subject", 1)], unique=True
        )

    async def create(
        self, tenant_id: str, language: str | None, subject: str | None, tasks: dict[ModelTask, StoredTaskModel]
    ) -> ModelConfig:
        now = datetime.now(UTC).isoformat()
        doc = {
            "_id": ObjectId(), "tenant_id": tenant_id, "language": language, "subject": subject,
            "tasks": {t.value: v.model_dump() for t, v in tasks.items()}, "created_at": now, "updated_at": now,
        }
        await self._col.insert_one(doc)
        return ModelConfig.from_doc(doc)

    async def get(self, tenant_id: str, config_id: str) -> ModelConfig | None:
        doc = await self._col.find_one({"_id": _oid(config_id), "tenant_id": tenant_id})
        return ModelConfig.from_doc(doc) if doc else None

    async def list_for_tenant(self, tenant_id: str) -> list[ModelConfig]:
        docs = await self._col.find({"tenant_id": tenant_id}).sort("created_at", 1).to_list(length=None)
        return [ModelConfig.from_doc(d) for d in docs]

    async def candidates(self, tenant_id: str, language: str | None, subject: str | None) -> list[ModelConfig]:
        query = {"tenant_id": tenant_id, "language": {"$in": [language, None]}, "subject": {"$in": [subject, None]}}
        return [ModelConfig.from_doc(d) for d in await self._col.find(query).to_list(length=None)]

    async def replace_tasks(
        self, tenant_id: str, config_id: str, tasks: dict[ModelTask, StoredTaskModel]
    ) -> ModelConfig | None:
        doc = await self._col.find_one_and_update(
            {"_id": _oid(config_id), "tenant_id": tenant_id},
            {"$set": {"tasks": {t.value: v.model_dump() for t, v in tasks.items()}, "updated_at": datetime.now(UTC).isoformat()}},
            return_document=ReturnDocument.AFTER,
        )
        return ModelConfig.from_doc(doc) if doc else None

    async def delete(self, tenant_id: str, config_id: str) -> bool:
        result = await self._col.delete_one({"_id": _oid(config_id), "tenant_id": tenant_id})
        return result.deleted_count == 1
