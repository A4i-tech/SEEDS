"""Teacher CRUD routes — /teacher/teachers, /teacher/{id}."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.asynchronous.database import AsyncDatabase

from app.models.requests.user_requests import TeacherUpdateRequest
from app.models.responses.login import MessageResponse
from app.models.responses.user import UserPublicResponse
from app.models.user import TimetableSlot
from app.platform.auth.dependencies import get_db, require_role, require_teacher
from app.platform.auth.hashing import hash_password
from app.platform.settings import get_settings
from app.repositories.classroom_repository import ClassroomRepository
from app.repositories.user_repository import UserRepository
from app.services.user_service import UserService, get_user_service

logger = logging.getLogger(__name__)

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

router = APIRouter(prefix="/teacher", tags=["Teachers"])


@router.get("/teachers", summary="List teachers in admin's school", status_code=status.HTTP_200_OK)
async def list_teachers_by_school(
    current_user: dict[str, Any] = Depends(require_role("school_admin")),
    service: UserService = Depends(get_user_service),
) -> list[UserPublicResponse]:
    school_id = current_user.get("school_id", "")
    if not school_id:
        return []
    teachers = await service.list_teachers_for_school(school_id, current_user.get("tenant_id", ""))
    result = [UserPublicResponse.from_domain(u) for u in teachers]
    result.sort(key=lambda u: u.name)
    return result


@router.get("/class-profile", summary="Class profile for the calling teacher", status_code=status.HTTP_200_OK)
async def get_class_profile(
    current_user: dict[str, Any] = Depends(require_teacher),
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, Any]:
    teacher_id = current_user["sub"]
    school_id = current_user["school_id"]
    classes = await ClassroomRepository(db).find_by_teacher_in_school(teacher_id, school_id)
    return {
        "success": True,
        "data": {
            "teacherId": teacher_id,
            "schoolId": school_id,
            "classes": [
                {
                    "sectionId": c.section_id,
                    "name": c.name,
                    "board": c.board,
                    "medium": c.medium,
                    "class": c.grade,
                    "section": c.section,
                    "subject": c.subject,
                    "strength": {"boys": None, "girls": None, "total": len(c.students)},
                    "abilitySpread": None,
                    "room": c.room.model_dump(exclude_none=True) if c.room else None,
                    "facilities": [],
                }
                for c in classes
            ],
        },
    }


def _timetable_response(slots: list[TimetableSlot], section_ids: dict[tuple, str]) -> list[dict[str, Any]]:
    return [{**s.model_dump(by_alias=True), "sectionId": section_ids.get((s.grade, s.section, s.subject))} for s in slots]


async def _section_ids(db: AsyncDatabase, teacher_id: str, school_id: str) -> dict[tuple, str]:  # type: ignore[type-arg]
    classes = await ClassroomRepository(db).find_by_teacher_in_school(teacher_id, school_id)
    return {(c.grade, c.section, c.subject): c.section_id for c in classes}


@router.get("/timetable", summary="Timetable of the calling teacher", status_code=status.HTTP_200_OK)
async def get_timetable(
    current_user: dict[str, Any] = Depends(require_teacher),
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, Any]:
    teacher_id = current_user["sub"]
    school_id = current_user["school_id"]
    user = await UserRepository(db).find_by_id(teacher_id)
    return {
        "success": True,
        "data": {
            "timetable": _timetable_response(user.timetable, await _section_ids(db, teacher_id, school_id)),
            "timetableSource": user.timetableSource,
            "timetableUpdatedAt": user.timetableUpdatedAt,
        },
    }


@router.put("/timetable", summary="Replace the timetable of the calling teacher", status_code=status.HTTP_200_OK)
async def put_timetable(
    body: list[TimetableSlot],
    current_user: dict[str, Any] = Depends(require_teacher),
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, Any]:
    teacher_id = current_user["sub"]
    school_id = current_user["school_id"]
    for s in body:
        if not (_TIME_RE.match(s.fromTime) and _TIME_RE.match(s.toTime)):
            raise HTTPException(status_code=400, detail="Time must use HH:mm in 24-hour format. Fix the slot times.")
        if s.fromTime >= s.toTime:
            raise HTTPException(status_code=400, detail="fromTime must be before toTime. Fix the slot times.")
    ordered = sorted(body, key=lambda s: (s.dayOfWeek, s.fromTime))
    for a, b in zip(ordered, ordered[1:], strict=False):
        if a.dayOfWeek == b.dayOfWeek and a.toTime > b.fromTime:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Slots {a.fromTime}-{a.toTime} and {b.fromTime}-{b.toTime} overlap on day "
                    f"{a.dayOfWeek}. Change one of the times."
                ),
            )
    section_ids = await _section_ids(db, teacher_id, school_id)
    for n, s in enumerate(body, start=1):
        if (s.grade, s.section, s.subject) not in section_ids:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Slot {n}: class {s.grade} section {s.section} subject {s.subject} is not in your "
                    "classes. Add it in your class setup or fix the slot."
                ),
            )
    updated_at = datetime.now(UTC)
    await UserRepository(db).update(
        teacher_id,
        {
            "timetable": [s.model_dump() for s in body],
            "timetableSource": "teacher",
            "timetableUpdatedAt": updated_at,
        },
    )
    return {
        "success": True,
        "data": {
            "timetable": _timetable_response(body, section_ids),
            "timetableSource": "teacher",
            "timetableUpdatedAt": updated_at,
        },
    }


@router.get("/schedule/now", summary="Whether the calling teacher is in class now", status_code=status.HTTP_200_OK)
async def get_schedule_now(
    now: str | None = None,
    current_user: dict[str, Any] = Depends(require_teacher),
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, Any]:
    if now is None:
        current = datetime.now(ZoneInfo("Asia/Kolkata"))
    else:
        if get_settings().env != "development":
            raise HTTPException(
                status_code=400,
                detail="The now parameter works only in development. Remove it to use the real time.",
            )
        try:
            current = datetime.fromisoformat(now)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="now must be an ISO 8601 time, for example 2026-12-02T10:30:00+05:30. Fix the value.",
            ) from None
        if current.tzinfo is None:
            current = current.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    teacher_id = current_user["sub"]
    school_id = current_user["school_id"]
    user = await UserRepository(db).find_by_id(teacher_id)
    day, hhmm = current.isoweekday(), current.strftime("%H:%M")
    slot = next((s for s in user.timetable if s.dayOfWeek == day and s.fromTime <= hhmm < s.toTime), None)
    if slot is None:
        return {
            "success": True,
            "data": {
                "inClass": False,
                "source": user.timetableSource,
                "until": None,
                "class": None,
                "section": None,
                "subject": None,
                "sectionId": None,
            },
        }
    section_id = (await _section_ids(db, teacher_id, school_id)).get((slot.grade, slot.section, slot.subject))
    return {
        "success": True,
        "data": {
            "inClass": True,
            "source": user.timetableSource,
            "until": slot.toTime,
            "class": slot.grade,
            "section": slot.section,
            "subject": slot.subject,
            "sectionId": section_id,
        },
    }


@router.patch(
    "/{teacher_id}", summary="Update a teacher (school_admin only)", status_code=status.HTTP_200_OK
)
async def update_teacher(
    teacher_id: str,
    body: TeacherUpdateRequest,
    current_user: dict[str, Any] = Depends(require_role("school_admin")),
    service: UserService = Depends(get_user_service),
) -> UserPublicResponse:
    caller_school = current_user.get("school_id", "")
    updates: dict[str, Any] = {}
    if body.name:
        updates["name"] = body.name.strip()
    if body.phone_number:
        updates["phone"] = body.phone_number
    if body.password:
        updates["hashed_password"] = await hash_password(body.password)

    if "board" in body.model_fields_set:
        updates["board"] = body.board
    if "grades" in body.model_fields_set:
        updates["grades"], updates["subjects"] = body.grades, body.subjects
    if not updates:
        raise HTTPException(
            status_code=400, detail="At least one field (name, phone_number, password, board, grades and subjects) is required"
        )
    updated = await service.update_teacher(teacher_id, updates, caller_school)
    return UserPublicResponse.from_domain(updated)


@router.delete(
    "/{teacher_id}", summary="Delete a teacher (school_admin only)", status_code=status.HTTP_200_OK
)
async def delete_teacher(
    teacher_id: str,
    current_user: dict[str, Any] = Depends(require_role("school_admin")),
    service: UserService = Depends(get_user_service),
) -> MessageResponse:
    caller_school = current_user.get("school_id", "")
    await service.delete_teacher(teacher_id, caller_school)
    return MessageResponse(message="Teacher deleted successfully")
