from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.models.classroom import class_key
from app.models.requests.user_requests import TimetableSlotRequest
from app.models.responses.teacher_schedule import (
    ClassProfile,
    ClassProfileItem,
    ClassStrength,
    InClass,
    NotInClass,
    Timetable,
    TimetableSlotItem,
)
from app.models.user import TimetableSlot
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import AppError
from app.repositories.classroom_repository import ClassroomRepository
from app.repositories.user_repository import UserRepository

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class TeacherScheduleService:
    def __init__(self, db: AsyncDatabase[Any]) -> None:
        self._user_repo = UserRepository(db)
        self._class_repo = ClassroomRepository(db)

    async def class_profile(self, teacher_id: str, school_id: str) -> ClassProfile:
        classes = await self._class_repo.find_by_teacher_in_school(teacher_id, school_id)
        return ClassProfile(
            teacher_id=teacher_id,
            school_id=school_id,
            classes=[
                ClassProfileItem(
                    **c.identity.model_dump(),
                    section_id=c.section_id,
                    name=c.name,
                    section=c.section,
                    strength=ClassStrength(total=len(c.students)),
                    facilities=c.facilities,
                )
                for c in classes
                if c.identity
            ],
        )

    async def get_timetable(self, teacher_id: str, school_id: str) -> Timetable:
        user = await self._user_repo.find_by_id(teacher_id)
        section_ids = await self._section_ids(teacher_id, school_id)
        return Timetable(
            timetable=self._items(user.timetable, section_ids),
            timetable_source=user.timetable_source,
            timetable_updated_at=user.timetable_updated_at,
        )

    async def replace_timetable(
        self, teacher_id: str, school_id: str, slots: list[TimetableSlotRequest]
    ) -> Timetable:
        for s in slots:
            if not (_TIME_RE.match(s.from_time) and _TIME_RE.match(s.to_time)):
                raise AppError("INVALID_SLOT_TIME", "Time must use HH:mm in 24-hour format. Fix the slot times.")
            if s.from_time >= s.to_time:
                raise AppError("INVALID_SLOT_TIME", "fromTime must be before toTime. Fix the slot times.")
        ordered = sorted(slots, key=lambda s: (s.day_of_week, s.from_time))
        for a, b in zip(ordered, ordered[1:], strict=False):
            if a.day_of_week == b.day_of_week and a.to_time > b.from_time:
                raise AppError(
                    "SLOTS_OVERLAP",
                    f"Slots {a.from_time}-{a.to_time} and {b.from_time}-{b.to_time} overlap on day "
                    f"{a.day_of_week}. Change one of the times.",
                )
        section_ids = await self._section_ids(teacher_id, school_id)
        for n, s in enumerate(slots, start=1):
            if class_key(s.grade, s.section, s.subject) not in section_ids:
                raise AppError(
                    "SLOT_CLASS_UNKNOWN",
                    f"Slot {n}: class {s.grade} section {s.section} subject {s.subject} is not in your "
                    "classes. Add it in your class setup or fix the slot.",
                )
        updated_at = datetime.now(UTC)
        await self._user_repo.update(
            teacher_id,
            {
                "timetable": [s.model_dump() for s in slots],
                "timetable_source": "teacher",
                "timetable_updated_at": updated_at,
            },
        )
        return Timetable(
            timetable=self._items(slots, section_ids),
            timetable_source="teacher",
            timetable_updated_at=updated_at,
        )

    async def schedule_now(self, teacher_id: str, school_id: str, current: datetime) -> InClass | NotInClass:
        user = await self._user_repo.find_by_id(teacher_id)
        day, hhmm = current.isoweekday(), current.strftime("%H:%M")
        for slot in self._items(user.timetable, await self._section_ids(teacher_id, school_id)):
            if slot.day_of_week == day and slot.from_time <= hhmm < slot.to_time:
                return InClass(
                    source=user.timetable_source,
                    until=slot.to_time,
                    grade=slot.grade,
                    section=slot.section,
                    subject=slot.subject,
                    section_id=slot.section_id,
                )
        return NotInClass(source=user.timetable_source)

    async def _section_ids(self, teacher_id: str, school_id: str) -> dict[tuple, str]:
        classes = await self._class_repo.find_by_teacher_in_school(teacher_id, school_id)
        return {
            class_key(c.identity.grade, c.section, c.identity.subject): c.section_id for c in classes if c.identity
        }

    @staticmethod
    def _items(
        slots: Sequence[TimetableSlot | TimetableSlotRequest], section_ids: dict[tuple, str]
    ) -> list[TimetableSlotItem]:
        return [
            TimetableSlotItem(**s.model_dump(), section_id=section_ids[key])
            for s in slots
            if (key := class_key(s.grade, s.section, s.subject)) in section_ids
        ]


def get_teacher_schedule_service(db: AsyncDatabase[Any] = Depends(get_db)) -> TeacherScheduleService:
    return TeacherScheduleService(db)
