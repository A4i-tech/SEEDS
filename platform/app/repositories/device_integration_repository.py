from __future__ import annotations

from pymongo.asynchronous.database import AsyncDatabase

from app.models.device_integration import DeviceIntegration
from app.repositories.base_repository import BaseRepository


class DeviceIntegrationRepository(BaseRepository):
    COLLECTION = "deviceIntegrations"

    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db[self.COLLECTION]

    @classmethod
    async def ensure_indexes(cls, db: AsyncDatabase) -> None:
        await db[cls.COLLECTION].create_index("device_type", unique=True)

    async def find_enabled_by_device_type(self, device_type: str) -> DeviceIntegration | None:
        doc = await self._col.find_one({"device_type": device_type, "enabled": True})
        return DeviceIntegration.model_validate(doc) if doc else None

    async def find_enabled(self) -> list[DeviceIntegration]:
        docs = await self._col.find({"enabled": True}).sort("device_type", 1).to_list(None)
        return [DeviceIntegration.model_validate(doc) for doc in docs]
