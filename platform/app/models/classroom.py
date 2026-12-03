"""Classroom domain model (from Class.js)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.utils.section_id import section_id


class RoomProfile(BaseModel):
    projector: bool | None = None
    ifpPanel: bool | None = None
    power: Literal["reliable", "intermittent", "none", "unknown"] | None = None

    @model_validator(mode="before")
    @classmethod
    def _from_legacy_word(cls, value):
        if value == "projector":
            return {"projector": True}
        if value == "ifpPanel":
            return {"ifpPanel": True}
        if value == "power":
            return {"power": "reliable"}
        return value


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
    room: RoomProfile | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def section_id(self) -> str:
        return section_id(
            self.school_id, self.board, self.medium, self.grade, self.section, self.id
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


