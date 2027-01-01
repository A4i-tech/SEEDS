from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.models.user import TimetableSlot

_CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class _Envelope(BaseModel):
    success: bool = True


class ClassStrength(BaseModel):
    total: int


class ClassProfileItem(BaseModel):
    model_config = _CAMEL

    section_id: str
    name: str
    board: str
    medium: str
    grade: int = Field(alias="class")
    section: str
    subject: str
    strength: ClassStrength
    facilities: list[str]


class ClassProfile(BaseModel):
    model_config = _CAMEL

    teacher_id: str
    school_id: str
    classes: list[ClassProfileItem]


class ClassProfileResponse(_Envelope):
    data: ClassProfile


class TimetableSlotItem(TimetableSlot):
    section_id: str


class Timetable(BaseModel):
    model_config = _CAMEL

    timetable: list[TimetableSlotItem]
    timetable_source: str | None
    timetable_updated_at: datetime | None


class TimetableResponse(_Envelope):
    data: Timetable


class NotInClass(BaseModel):
    model_config = _CAMEL

    in_class: Literal[False] = False
    source: str | None


class InClass(BaseModel):
    model_config = _CAMEL

    in_class: Literal[True] = True
    source: str | None
    until: str
    grade: int = Field(alias="class")
    section: str
    subject: str
    section_id: str


class ScheduleNowResponse(_Envelope):
    data: InClass | NotInClass
