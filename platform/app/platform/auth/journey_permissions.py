"""Role -> permission grants returned by the journey identity contract (/journey/login, /journey/me).

SEEDS authorises by role. The agentic journey checks a named permission, so the mapping lives
here, in the backend that owns the roles, and clients never infer access from a role string.
Only teachers are admitted for now.
"""

from __future__ import annotations

from app.platform.error_handling import ForbiddenError

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "teacher": ("agentic.journey.use",),
}


def permissions_for_role(role: str) -> list[str]:
    return list(ROLE_PERMISSIONS.get(role, ()))


def grants_for(role: str, school_id: str | None) -> list[dict[str, str | None]]:
    """Grants as {permission, scopeType, dep}. A teacher's access is scoped to their school, so scopeType is
    SCHOOL and dep is always the school id. A teacher with no school id gets no grants: the call is refused."""
    names = permissions_for_role(role)
    if names and not school_id:
        raise ForbiddenError("teacher is not attached to a school")
    return [{"permission": name, "scopeType": "SCHOOL", "dep": school_id} for name in names]
