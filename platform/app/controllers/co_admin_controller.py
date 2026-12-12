from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status

from app.models.requests.auth_requests import CoAdminCreateRequest
from app.models.responses.user import UserPublicResponse
from app.platform.auth.dependencies import require_tenant_owner
from app.services.co_admin_service import CoAdminService, get_co_admin_service

router = APIRouter(prefix="/tenant", tags=["Auth"])


@router.post(
    "/co-admins",
    summary="Create a co-admin for this tenant (owner only)",
    description="Request carries name, email and password. Duplicate email returns 409.",
    status_code=status.HTTP_201_CREATED,
    response_model_exclude_none=True,
    responses={409: {"description": "Email already taken"}},
)
async def create_co_admin(
    body: CoAdminCreateRequest,
    current_user: dict[str, Any] = Depends(require_tenant_owner),
    service: CoAdminService = Depends(get_co_admin_service),
) -> UserPublicResponse:
    user = await service.register_co_admin(current_user["sub"], body)

    return UserPublicResponse.from_domain(user)


@router.get("/co-admins", summary="List co-admins for this tenant (owner only)")
async def list_co_admins(
    current_user: dict[str, Any] = Depends(require_tenant_owner),
    service: CoAdminService = Depends(get_co_admin_service),
) -> list[UserPublicResponse]:
    users = await service.list_co_admins(current_user["sub"])

    return [UserPublicResponse.from_domain(u) for u in users]
