from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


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


class ClassProfileResponse(BaseModel):
    success: bool = True
    data: ClassProfile


class TimetableSlotItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    dayOfWeek: int
    period: int
    fromTime: str
    toTime: str
    grade: int = Field(alias="class")
    section: str
    subject: str
    sectionId: str


class Timetable(BaseModel):
    timetable: list[TimetableSlotItem]
    timetableSource: str | None
    timetableUpdatedAt: datetime | None


class TimetableResponse(BaseModel):
    success: bool = True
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


class ScheduleNowResponse(BaseModel):
    success: bool = True
    data: ScheduleNow
