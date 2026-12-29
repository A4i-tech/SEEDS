"""Request schemas for student and teacher CRUD endpoints — snake_case only."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StudentCreateRequest(BaseModel):
    name: str
    phone_number: str


class StudentUpdateRequest(BaseModel):
    name: str | None = None
    phone_number: str | None = None


class TeacherUpdateRequest(BaseModel):
    name: str | None = None
    phone_number: str | None = None
    password: str | None = None


class TimetableSlotRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    dayOfWeek: int = Field(ge=1, le=7)
    period: int = Field(ge=1, le=12)
    fromTime: str
    toTime: str
    grade: int = Field(alias="class")
    section: str
    subject: str
