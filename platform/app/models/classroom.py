"""Classroom domain model (from Class.js)."""

from __future__ import annotations

import hashlib
from datetime import datetime

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field


def section_id(
    school_id: str,
    board: str | None,
    medium: str | None,
    grade: int | None,
    section: str,
    subject: str | None,
    class_id: str,
) -> str:
    # Must match the Shiksha hash input byte for byte.
    if grade is None:
        raw = f"seeds-class|{class_id}"
    else:
        raw = f"{school_id}|{board or ''}|{medium or ''}|{grade}|{section}|{subject or ''}"
    return "sec_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class Classroom(BaseModel):
    """MongoDB document for a classroom, maps to the 'classes' collection."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(alias="_id")
    school_id: str
    name: str
    teacher: str  # teacher user id
    students: list[str] = Field(default_factory=list)  # ObjectId refs stored as str
    leaders: list[str] = Field(default_factory=list)  # ObjectId refs stored as str
    content_ids: list[str] = Field(default_factory=list)
    grade: int | None = Field(None, ge=1, le=12)
    section: str = Field("A", pattern=r"^[A-Z0-9]{1,3}$")
    subject: str | None = None
    board: str | None = None
    medium: str | None = None
    facilities: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def section_id(self) -> str:
        return section_id(
            self.school_id, self.board, self.medium, self.grade, self.section, self.subject, self.id
        )

    @classmethod
    def from_mongo(cls, doc: dict) -> Classroom:
        if doc is None:
            return None  # type: ignore[return-value]
        d = dict(doc)
        if "_id" in d and isinstance(d["_id"], ObjectId):
            d["_id"] = str(d["_id"])
        if "school_id" in d and isinstance(d["school_id"], ObjectId):
            d["school_id"] = str(d["school_id"])
        for list_field in ("students", "leaders"):
            if list_field in d:
                d[list_field] = [str(v) if isinstance(v, ObjectId) else v for v in d[list_field]]
        return cls.model_validate(d)


