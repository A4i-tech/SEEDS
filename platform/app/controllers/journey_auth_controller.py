from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status

from app.models.requests.auth_requests import JourneyLoginRequest
from app.models.responses.login import JourneyData, JourneyResponse
from app.platform.auth.dependencies import require_teacher
from app.services.auth_service import AuthService, get_auth_service

router = APIRouter(prefix="/journey", tags=["Journey identity"])


@router.post(
    "/login",
    summary="Journey login (teacher)",
    status_code=status.HTTP_200_OK,
    response_model_exclude_none=True,
)
async def journey_login(
    body: JourneyLoginRequest,
    service: AuthService = Depends(get_auth_service),
) -> JourneyResponse:
    result = await service.login_teacher(body.identifier, body.secret)
    return JourneyResponse(data=JourneyData.from_domain(result["user"], result["classes"], result["access_token"]))


@router.get(
    "/me",
    summary="Journey session (teacher)",
    status_code=status.HTTP_200_OK,
    response_model_exclude_none=True,
)
async def journey_me(
    current_user: dict[str, Any] = Depends(require_teacher),
    service: AuthService = Depends(get_auth_service),
) -> JourneyResponse:
    user, classes = await service.get_journey_teacher(current_user["sub"])
    return JourneyResponse(data=JourneyData.from_domain(user, classes))


@router.post(
    "/logout",
    summary="Journey logout (teacher)",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_teacher)],
    response_model_exclude_none=True,
)
async def journey_logout() -> JourneyResponse:
    return JourneyResponse()
