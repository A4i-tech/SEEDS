"""Journey identity contract: /journey/login credentials, scoped grants, and logout revoking only the caller's sessions."""
from __future__ import annotations

import pytest

from app.models.user import UserCreate, UserRole
from app.platform.auth.hashing import hash_password
from app.platform.auth.journey_permissions import grants_for
from starlette.requests import Request

from app.platform.auth.dependencies import get_current_user, get_header_token_user
from app.platform.error_handling import ForbiddenError, UnauthorizedError
from app.platform.settings import Settings
from app.platform.telemetry import configure_telemetry
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from tests.support.mongomock_async import AsyncMongoMockClient

PASSWORD = "correct-horse"


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture(autouse=True)
def _telemetry():
    configure_telemetry(Settings(secret_key="test-secret-key-for-tests-32chars!!"))


async def _user(db, *, role=UserRole.TEACHER, phone="9000000001", email=None, active=True, school_id="school-1", password=PASSWORD):
    return await UserRepository(db).create(
        UserCreate(role=role, name="T", phone=phone, email=email, hashed_password=await hash_password(password), school_id=school_id, is_active=active)
    )


class TestLoginTeacher:
    async def test_correct_password_by_phone_and_by_email(self, mock_db):
        await _user(mock_db, phone="9000000001", email="t@example.com")
        svc = AuthService(mock_db)
        assert (await svc.login_teacher("9000000001", PASSWORD))["access_token"]
        assert (await svc.login_teacher("t@example.com", PASSWORD))["access_token"]

    async def test_a_wrong_password_is_refused(self, mock_db):
        """The password check is awaited: a missing await made every password pass."""
        await _user(mock_db)
        with pytest.raises(UnauthorizedError):
            await AuthService(mock_db).login_teacher("9000000001", "not-the-password")

    @pytest.mark.parametrize("kwargs", [{"active": False}, {"role": UserRole.TENANT, "email": "x@example.com", "phone": None}])
    async def test_inactive_and_non_teacher_users_are_refused(self, mock_db, kwargs):
        await _user(mock_db, **kwargs)
        ident = kwargs.get("email") or "9000000001"
        with pytest.raises(UnauthorizedError):
            await AuthService(mock_db).login_teacher(ident, PASSWORD)

    async def test_an_unknown_user_is_refused(self, mock_db):
        with pytest.raises(UnauthorizedError):
            await AuthService(mock_db).login_teacher("9999999999", PASSWORD)


class TestLogoutAll:
    async def test_revokes_only_the_owner_sessions(self, mock_db):
        a = await _user(mock_db, phone="9000000001")
        b = await _user(mock_db, phone="9000000002")
        svc = AuthService(mock_db)
        await svc.login_teacher("9000000001", PASSWORD)
        await svc.login_teacher("9000000002", PASSWORD)
        await svc.logout_all(str(a.id))
        col = mock_db["userRefreshTokens"]
        assert await col.count_documents({"owner_id": str(a.id), "revoked": False}) == 0
        assert await col.count_documents({"owner_id": str(b.id), "revoked": False}) == 1


def test_grants_are_school_scoped():
    assert grants_for("teacher", "school-1") == [{"permission": "agentic.journey.use", "scopeType": "SCHOOL", "dep": "school-1"}]
    assert grants_for("tenant", "school-1") == []


@pytest.mark.parametrize("school_id", [None, ""])
def test_a_teacher_without_a_school_gets_no_grants(school_id):
    with pytest.raises(ForbiddenError):
        grants_for("teacher", school_id)


async def test_a_teacher_without_a_school_cannot_log_in_and_no_session_is_created(mock_db):
    await _user(mock_db, school_id=None)
    with pytest.raises(ForbiddenError):
        await AuthService(mock_db).login_teacher("9000000001", PASSWORD)
    assert await mock_db["userRefreshTokens"].count_documents({}) == 0


def _request(query: bytes = b"", headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/journey/me", "query_string": query, "headers": headers or []})


async def test_the_journey_dependency_ignores_a_token_in_the_query_string():
    with pytest.raises(UnauthorizedError):
        await get_header_token_user(_request(b"token=anything"), None)


async def test_the_journey_dependency_ignores_a_query_token_the_shared_one_reads(monkeypatch):
    seen = {}

    def fake_verify(token):
        seen["token"] = token
        return {"sub": "u1", "role": "teacher"}

    monkeypatch.setattr("app.platform.auth.dependencies.verify_token", fake_verify)
    # The shared dependency still reads the query token (streaming clients); the journey one must not.
    assert (await get_current_user(_request(b"token=abc"), None))["sub"] == "u1" and seen["token"] == "abc"
    seen.clear()
    with pytest.raises(UnauthorizedError):
        await get_header_token_user(_request(b"token=abc"), None)
    assert seen == {}
    assert (await get_header_token_user(_request(), "from-header"))["sub"] == "u1" and seen["token"] == "from-header"


def test_me_and_logout_use_the_header_only_dependency():
    """Wiring: both authenticated journey routes depend on the header-only user, not the shared one."""
    import inspect

    from app.controllers.journey_auth_controller import journey_logout, journey_me

    for endpoint in (journey_me, journey_logout):
        check = inspect.signature(endpoint).parameters["current_user"].default.dependency
        assert inspect.signature(check).parameters["user"].default.dependency is get_header_token_user
