from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import TimetableSlot


class _Envelope(BaseModel):
    success: bool = True


class ClassStrength(BaseModel):
    boys: int | None = None
    girls: int | None = None
    total: int


class ClassProfileItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sectionId: str
    name: str
    board: str | None
    medium: str | None
    grade: int | None = Field(alias="class")
    section: str
    subject: str | None
    strength: ClassStrength
    abilitySpread: None = None
    # The journey app reads this key.
    room: None = None
    facilities: list[str]


class ClassProfile(BaseModel):
    teacherId: str
    schoolId: str
    classes: list[ClassProfileItem]


class ClassProfileResponse(_Envelope):
    data: ClassProfile


class TimetableSlotItem(TimetableSlot):
    sectionId: str


class Timetable(BaseModel):
    timetable: list[TimetableSlotItem]
    timetableSource: str | None
    timetableUpdatedAt: datetime | None


class TimetableResponse(_Envelope):
    data: Timetable


class ScheduleNow(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    inClass: bool
    source: str | None
    until: str | None = None
    grade: int | None = Field(None, alias="class")
    section: str | None = None
    subject: str | None = None
    sectionId: str | None = None


class ScheduleNowResponse(_Envelope):
    data: ScheduleNow
