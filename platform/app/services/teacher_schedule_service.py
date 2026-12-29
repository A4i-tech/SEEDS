from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.models.classroom import class_key
from app.models.requests.user_requests import TimetableSlotRequest
from app.models.responses.teacher_schedule import (
    ClassProfile,
    ClassProfileItem,
    ClassStrength,
    ScheduleNow,
    Timetable,
    TimetableSlotItem,
)
from app.models.user import TimetableSlot
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import AppError
from app.platform.settings import get_settings
from app.repositories.classroom_repository import ClassroomRepository
from app.repositories.user_repository import UserRepository

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_IST = ZoneInfo("Asia/Kolkata")


class TeacherScheduleService:
    def __init__(self, db: AsyncDatabase[Any]) -> None:
        self._user_repo = UserRepository(db)
        self._class_repo = ClassroomRepository(db)

    async def class_profile(self, teacher_id: str, school_id: str) -> ClassProfile:
        classes = await self._class_repo.find_by_teacher_in_school(teacher_id, school_id)
        return ClassProfile(
            teacherId=teacher_id,
            schoolId=school_id,
            classes=[
                ClassProfileItem(
                    sectionId=c.sectionId,
                    name=c.name,
                    board=c.board,
                    medium=c.medium,
                    grade=c.grade,
                    section=c.section,
                    subject=c.subject,
                    strength=ClassStrength(total=len(c.students)),
                    facilities=c.facilities,
                )
                for c in classes
            ],
        )

    async def get_timetable(self, teacher_id: str, school_id: str) -> Timetable:
        user = await self._user_repo.find_by_id(teacher_id)
        section_ids = await self._section_ids(teacher_id, school_id)
        return Timetable(
            timetable=self._items(user.timetable, section_ids),
            timetableSource=user.timetableSource,
            timetableUpdatedAt=user.timetableUpdatedAt,
        )

    async def replace_timetable(
        self, teacher_id: str, school_id: str, slots: list[TimetableSlotRequest]
    ) -> Timetable:
        for s in slots:
            if not (_TIME_RE.match(s.fromTime) and _TIME_RE.match(s.toTime)):
                raise AppError("INVALID_SLOT_TIME", "Time must use HH:mm in 24-hour format. Fix the slot times.")
            if s.fromTime >= s.toTime:
                raise AppError("INVALID_SLOT_TIME", "fromTime must be before toTime. Fix the slot times.")
        ordered = sorted(slots, key=lambda s: (s.dayOfWeek, s.fromTime))
        for a, b in zip(ordered, ordered[1:], strict=False):
            if a.dayOfWeek == b.dayOfWeek and a.toTime > b.fromTime:
                raise AppError(
                    "SLOTS_OVERLAP",
                    f"Slots {a.fromTime}-{a.toTime} and {b.fromTime}-{b.toTime} overlap on day "
                    f"{a.dayOfWeek}. Change one of the times.",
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
                "timetableSource": "teacher",
                "timetableUpdatedAt": updated_at,
            },
        )
        return Timetable(
            timetable=self._items(slots, section_ids),
            timetableSource="teacher",
            timetableUpdatedAt=updated_at,
        )

    async def schedule_now(self, teacher_id: str, school_id: str, now: str | None) -> ScheduleNow:
        current = self._current_time(now)
        user = await self._user_repo.find_by_id(teacher_id)
        day, hhmm = current.isoweekday(), current.strftime("%H:%M")
        slots = self._items(user.timetable, await self._section_ids(teacher_id, school_id))
        slot = next((s for s in slots if s.dayOfWeek == day and s.fromTime <= hhmm < s.toTime), None)
        if slot is None:
            return ScheduleNow(inClass=False, source=user.timetableSource)
        return ScheduleNow(
            inClass=True,
            source=user.timetableSource,
            until=slot.toTime,
            grade=slot.grade,
            section=slot.section,
            subject=slot.subject,
            sectionId=slot.sectionId,
        )

    async def _section_ids(self, teacher_id: str, school_id: str) -> dict[tuple, str]:
        classes = await self._class_repo.find_by_teacher_in_school(teacher_id, school_id)
        return {class_key(c.grade, c.section, c.subject): c.sectionId for c in classes if c.grade and c.subject}

    @staticmethod
    def _items(
        slots: Sequence[TimetableSlot | TimetableSlotRequest], section_ids: dict[tuple, str]
    ) -> list[TimetableSlotItem]:
        return [
            TimetableSlotItem(**s.model_dump(), sectionId=section_ids[key])
            for s in slots
            if (key := class_key(s.grade, s.section, s.subject)) in section_ids
        ]

    @staticmethod
    def _current_time(now: str | None) -> datetime:
        if now is None:
            return datetime.now(_IST)
        if get_settings().env != "development":
            raise AppError(
                "NOW_NOT_ALLOWED", "The now parameter works only in development. Remove it to use the real time."
            )
        try:
            current = datetime.fromisoformat(now)
        except ValueError:
            raise AppError(
                "INVALID_NOW", "now must be an ISO 8601 time, for example 2026-12-02T10:30:00+05:30. Fix the value."
            ) from None
        return current.astimezone(_IST) if current.tzinfo else current.replace(tzinfo=_IST)


def get_teacher_schedule_service(db: AsyncDatabase[Any] = Depends(get_db)) -> TeacherScheduleService:
    return TeacherScheduleService(db)
