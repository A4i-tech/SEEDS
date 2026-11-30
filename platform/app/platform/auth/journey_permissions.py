"""Role -> permission grants returned by the journey identity contract (/journey/login, /journey/me).

SEEDS authorises by role. The agentic journey checks a named permission, so the mapping lives
here, in the backend that owns the roles, and clients never infer access from a role string.
Only teachers are admitted for now.
"""

from __future__ import annotations

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "teacher": ("agentic.journey.use",),
}


def permissions_for_role(role: str) -> list[str]:
    return list(ROLE_PERMISSIONS.get(role, ()))


def grants_for(role: str, school_id: str | None) -> list[dict[str, str | None]]:
    """The same grants shape Shiksha returns: {permission, scopeType, dep}. A teacher's access is scoped to
    their school, so scopeType is SCHOOL and dep is the school id (None for a teacher not yet attached to one)."""
    return [{"permission": name, "scopeType": "SCHOOL", "dep": school_id or None} for name in permissions_for_role(role)]
