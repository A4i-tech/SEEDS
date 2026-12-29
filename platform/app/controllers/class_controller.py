"""Classroom CRUD routes — /class/*."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, status

from app.models.requests.school_requests import ClassroomUpsertRequest
from app.models.responses.classroom import ClassroomDetailResponse, ClassroomResponse
from app.models.responses.login import MessageResponse
from app.platform.auth.dependencies import require_school_role
from app.platform.error_handling import ForbiddenError
from app.services.school_service import SchoolService, get_school_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/class", tags=["Classes"])

# Mirrors classRouter.js: authorizeRole(TEACHER_ROLE, CONTENT_CREATOR_ROLE)
_require_class_access = require_school_role("teacher", "content_creator")


@router.get("", summary="List classes for the calling teacher", status_code=status.HTTP_200_OK)
async def list_classes(
    current_user: dict[str, Any] = Depends(_require_class_access),
    service: SchoolService = Depends(get_school_service),
) -> list[ClassroomResponse]:
    # Legacy classRouter.js only filters by req.userId — no school_id param
    teacher_id = current_user.get("sub", "")
    classrooms = await service.list_classrooms_by_teacher(teacher_id)
    return [ClassroomResponse.from_domain(c) for c in classrooms]


@router.get("/{class_id}", summary="Get class by ID", status_code=status.HTTP_200_OK)
async def get_class(
    class_id: str,
    current_user: dict[str, Any] = Depends(_require_class_access),
    service: SchoolService = Depends(get_school_service),
) -> ClassroomDetailResponse:
    detail = await service.get_classroom_detail(class_id)
    if detail.teacher != current_user["sub"]:
        raise ForbiddenError("not classroom owner")
    return detail


@router.post("", summary="Create or update a class", status_code=status.HTTP_200_OK)
async def upsert_class(
    body: ClassroomUpsertRequest,
    current_user: dict[str, Any] = Depends(_require_class_access),
    service: SchoolService = Depends(get_school_service),
) -> ClassroomResponse:
    teacher_id = current_user.get("sub", "")
    school_id = current_user["school_id"]
    classroom = await service.upsert_classroom(body, teacher_id, school_id)

    return ClassroomResponse.from_domain(classroom)


@router.delete("/{class_id}", summary="Delete a class", status_code=status.HTTP_200_OK)
async def delete_class(
    class_id: str,
    current_user: dict[str, Any] = Depends(_require_class_access),
    service: SchoolService = Depends(get_school_service),
) -> MessageResponse:
    await service.delete_classroom(class_id)
    return MessageResponse(message="Class deleted successfully")
