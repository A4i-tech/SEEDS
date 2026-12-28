"""Classroom repository — PyMongo async data access for the classes collection."""
from __future__ import annotations

from datetime import UTC, datetime

from pymongo.asynchronous.database import AsyncDatabase

from app.models.classroom import Classroom
from app.models.requests.school_requests import ClassroomCreate
from app.repositories.base_repository import BaseRepository


class ClassroomRepository(BaseRepository):
    """Async PyMongo repository for the 'classes' collection."""

    COLLECTION = "classes"

    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db[self.COLLECTION]

    async def find_by_id(self, id: str) -> Classroom | None:
        doc = await self._col.find_one({"_id": self._to_id(id)})
        return Classroom.from_mongo(doc) if doc else None

    async def find_by_school(self, school_id: str) -> list[Classroom]:
        cursor = self._col.find({"school_id": school_id})
        docs = await cursor.to_list(length=None)
        return [Classroom.from_mongo(d) for d in docs]

    async def count_by_school(self, school_id: str) -> int:
        return await self._col.count_documents({"school_id": school_id})

    async def find_by_teacher(self, teacher_id: str) -> list[Classroom]:
        cursor = self._col.find({"teacher": teacher_id})
        docs = await cursor.to_list(length=None)
        return [Classroom.from_mongo(d) for d in docs]

    async def find_by_teacher_in_school(self, teacher_id: str, school_id: str) -> list[Classroom]:
        cursor = self._col.find({"teacher": teacher_id, "school_id": school_id})
        docs = await cursor.to_list(length=None)
        return [Classroom.from_mongo(d) for d in docs]

    async def create(self, classroom: ClassroomCreate) -> Classroom:
        now = datetime.now(UTC)
        doc = classroom.model_dump()
        doc["created_at"] = now
        doc["updated_at"] = now
        result = await self._col.insert_one(doc)
        doc["_id"] = str(result.inserted_id)
        return Classroom.from_mongo(doc)

    async def assign(self, teacher_id: str, school_id: str, board: str | None, grades: list[int], subjects: list[str]) -> None:
        for grade in grades:
            for subject in subjects:
                if await self._col.find_one({"teacher": teacher_id, "grade": grade, "section": "A", "subject": subject}) is None:
                    await self.create(ClassroomCreate(
                        school_id=school_id, name=f"Class {grade} {subject}", teacher=teacher_id,
                        grade=grade, subject=subject, board=board,
                    ))

    async def update(self, id: str, updates: dict) -> Classroom | None:
        updates["updated_at"] = datetime.now(UTC)
        result = await self._col.find_one_and_update(
            {"_id": self._to_id(id)},
            {"$set": updates},
            return_document=True,
        )
        return Classroom.from_mongo(result) if result else None

    async def delete(self, id: str) -> bool:
        result = await self._col.delete_one({"_id": self._to_id(id)})
        return result.deleted_count > 0
