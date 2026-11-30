"""Journey identity contract: /journey/login credentials, scoped grants, and logout revoking only the caller's sessions."""
from __future__ import annotations

import pytest

from app.models.user import UserCreate, UserRole
from app.platform.auth.hashing import hash_password
from app.platform.auth.journey_permissions import grants_for
from app.platform.error_handling import UnauthorizedError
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
    assert grants_for("teacher", None)[0]["dep"] is None
    assert grants_for("tenant", "school-1") == []
