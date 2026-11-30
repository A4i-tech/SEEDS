"""Platform-neutral identity contract for the agentic journey.

A client logs in with the identifier and secret below and resolves a token with /journey/me:

    POST /journey/login  {identifier, secret}  ->  {success, data: {token, user, permissions}}
    GET  /journey/me     Authorization: Bearer ->  {success, data: {user, permissions}}
    POST /journey/logout Authorization: Bearer ->  {success}

user = {id, name, phone, profile}; permissions = grants [{permission, scopeType, dep}] (SCHOOL scope, dep = the teacher's school id).
Teachers only, and only teachers attached to a school. The token is read from the Authorization header only; a token in the
query string or path is never accepted. Existing /teacher/* and /auth/login routes are unchanged.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from app.models.responses.user import UserPublicResponse
from app.platform.auth.dependencies import require_role
from app.platform.auth.journey_permissions import grants_for
from app.services.auth_service import AuthService, get_auth_service

router = APIRouter(prefix="/journey", tags=["Journey identity"])


class JourneyLoginRequest(BaseModel):
    identifier: str
    secret: str


def _contract_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user.get("id") or "",
        "name": user.get("name") or "",
        "phone": user.get("phone_number") or user.get("email") or "",
        "profile": {},
    }


@router.post("/login", summary="Journey login (teacher)", status_code=status.HTTP_200_OK)
async def journey_login(
    body: JourneyLoginRequest,
    service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    result = await service.login_teacher(body.identifier.strip(), body.secret)
    user = result["user"]
    return {
        "success": True,
        "data": {
            "token": result["access_token"],
            "user": _contract_user(user),
            "permissions": grants_for(user.get("role", ""), user.get("school_id")),
        },
    }


@router.get("/me", summary="Journey session (teacher)", status_code=status.HTTP_200_OK)
async def journey_me(
    current_user: dict[str, Any] = Depends(require_role("teacher", header_only=True)),
    service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    user = await service.get_user_profile(current_user.get("sub", ""), "Teacher")
    public = UserPublicResponse.from_domain(user).to_response()
    return {
        "success": True,
        "data": {"user": _contract_user(public), "permissions": grants_for(public.get("role", ""), public.get("school_id"))},
    }


@router.post("/logout", summary="Journey logout (teacher)", status_code=status.HTTP_200_OK)
async def journey_logout(
    current_user: dict[str, Any] = Depends(require_role("teacher", header_only=True)),
    service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    """Revokes the teacher's refresh sessions. The short-lived access token expires on its own."""
    await service.logout_all(current_user.get("sub", ""))
    return {"success": True}
