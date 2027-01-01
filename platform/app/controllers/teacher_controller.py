"""Teacher CRUD routes — /teacher/teachers, /teacher/{id}."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import AwareDatetime

from app.models.requests.school_requests import ClassroomUpsertRequest
from app.models.requests.user_requests import TeacherUpdateRequest, TimetableSlotRequest
from app.models.responses.classroom import ClassroomResponse
from app.models.responses.login import MessageResponse
from app.models.responses.teacher_schedule import (
    ClassProfileResponse,
    ScheduleNowResponse,
    TimetableResponse,
)
from app.models.responses.user import UserPublicResponse
from app.platform.auth.dependencies import require_role, require_school_role, require_teacher
from app.platform.auth.hashing import hash_password
from app.platform.error_handling import AppError
from app.platform.settings import get_settings
from app.services.school_service import SchoolService, get_school_service
from app.services.teacher_schedule_service import (
    TeacherScheduleService,
    get_teacher_schedule_service,
)
from app.services.user_service import UserService, get_user_service

logger = logging.getLogger(__name__)
_IST = ZoneInfo("Asia/Kolkata")

router = APIRouter(prefix="/teacher", tags=["Teachers"])

_require_school_admin = require_school_role("school_admin")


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
    service: TeacherScheduleService = Depends(get_teacher_schedule_service),
) -> ClassProfileResponse:
    data = await service.class_profile(current_user["sub"], current_user["school_id"])
    return ClassProfileResponse(data=data)


@router.get("/timetable", summary="Timetable of the calling teacher", status_code=status.HTTP_200_OK)
async def get_timetable(
    current_user: dict[str, Any] = Depends(require_teacher),
    service: TeacherScheduleService = Depends(get_teacher_schedule_service),
) -> TimetableResponse:
    data = await service.get_timetable(current_user["sub"], current_user["school_id"])
    return TimetableResponse(data=data)


@router.put("/timetable", summary="Replace the timetable of the calling teacher", status_code=status.HTTP_200_OK)
async def put_timetable(
    body: list[TimetableSlotRequest],
    current_user: dict[str, Any] = Depends(require_teacher),
    service: TeacherScheduleService = Depends(get_teacher_schedule_service),
) -> TimetableResponse:
    data = await service.replace_timetable(current_user["sub"], current_user["school_id"], body)
    return TimetableResponse(data=data)


def current_time(
    request: Request,
    now: Annotated[AwareDatetime, Query(default_factory=lambda: datetime.now(_IST))],
) -> datetime:
    if "now" in request.query_params and get_settings().env != "development":
        raise AppError("NOW_NOT_ALLOWED", "The now parameter works only in development. Remove it to use the real time.")
    return now.astimezone(_IST)


@router.get("/schedule/now", summary="Whether the calling teacher is in class now", status_code=status.HTTP_200_OK)
async def get_schedule_now(
    current: datetime = Depends(current_time),
    current_user: dict[str, Any] = Depends(require_teacher),
    service: TeacherScheduleService = Depends(get_teacher_schedule_service),
) -> ScheduleNowResponse:
    data = await service.schedule_now(current_user["sub"], current_user["school_id"], current)
    return ScheduleNowResponse(data=data)


@router.patch(
    "/{teacher_id}", summary="Update a teacher (school_admin only)", status_code=status.HTTP_200_OK
)
async def update_teacher(
    teacher_id: str,
    body: TeacherUpdateRequest,
    current_user: dict[str, Any] = Depends(require_role("school_admin")),
    service: UserService = Depends(get_user_service),
) -> UserPublicResponse:
    if not body.name and not body.phone_number and not body.password:
        raise HTTPException(
            status_code=400, detail="At least one field (name, phone_number, password) is required"
        )

    caller_school = current_user.get("school_id", "")
    updates: dict[str, Any] = {}
    if body.name:
        updates["name"] = body.name.strip()
    if body.phone_number:
        updates["phone"] = body.phone_number
    if body.password:
        updates["hashed_password"] = await hash_password(body.password)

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


@router.get(
    "/{teacher_id}/classes", summary="List classes of a teacher (school_admin only)", status_code=status.HTTP_200_OK
)
async def list_teacher_classes(
    teacher_id: str,
    current_user: dict[str, Any] = Depends(_require_school_admin),
    service: SchoolService = Depends(get_school_service),
) -> list[ClassroomResponse]:
    classrooms = await service.list_classrooms_by_school_teacher(teacher_id, current_user["school_id"])
    return [ClassroomResponse.from_domain(c) for c in classrooms]


@router.post(
    "/{teacher_id}/classes",
    summary="Create or update a class of a teacher (school_admin only)",
    status_code=status.HTTP_200_OK,
)
async def upsert_teacher_class(
    teacher_id: str,
    body: ClassroomUpsertRequest,
    current_user: dict[str, Any] = Depends(_require_school_admin),
    service: SchoolService = Depends(get_school_service),
) -> ClassroomResponse:
    classroom = await service.upsert_classroom_for_school_teacher(body, teacher_id, current_user["school_id"])
    return ClassroomResponse.from_domain(classroom)
