"""Classroom domain model (from Class.js)."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Annotated

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Section = Annotated[str, Field("A", pattern=r"^[A-Z0-9]{1,3}$")]
ClassText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ClassIdentity(BaseModel):
    grade: int = Field(ge=1, le=12)
    subject: ClassText
    board: ClassText
    medium: ClassText


def _hash_id(raw: str) -> str:
    return "sec_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def section_id(school_id: str, identity: ClassIdentity, section: str) -> str:
    # Must match the Shiksha hash input byte for byte.
    return _hash_id(
        f"{school_id}|{identity.board}|{identity.medium}|{identity.grade}|{section}|{identity.subject}"
    )


def fallback_section_id(class_id: str) -> str:
    return _hash_id(f"seeds-class|{class_id}")


def _default_section_id(data: dict) -> str:
    if data["identity"]:
        return section_id(data["school_id"], data["identity"], data["section"])
    return fallback_section_id(data["id"])


def class_key(grade: int, section: str, subject: str) -> tuple[int, str, str]:
    return grade, section, subject.strip().casefold()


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
    identity: ClassIdentity | None = None
    section: Section
    facilities: list[str] = Field(default_factory=list)
    section_id: str = Field(default_factory=_default_section_id)  # stored once, so an edit keeps the id
    created_at: datetime | None = None
    updated_at: datetime | None = None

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


