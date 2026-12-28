from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from jose import jwt as jose_jwt

from app.controllers.journey_auth_controller import journey_login, journey_logout, journey_me
from app.models.requests.auth_requests import JourneyLoginRequest
from app.models.user import UserCreate, UserRole
from app.platform.auth.hashing import hash_password
from app.platform.error_handling import AppError, UnauthorizedError
from app.platform.settings import Settings
from app.platform.telemetry import configure_telemetry
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from tests.support.mongomock_async import AsyncMongoMockClient


def _decode_access_token(token: str, settings: Settings) -> dict:
    return jose_jwt.decode(
        token,
        settings.secret_key,
        algorithms=["HS256"],
        issuer="platform",
    )


def _stored_token_id(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["test_seeds"]


@pytest.fixture(autouse=True)
def _telemetry():
    configure_telemetry(Settings(secret_key="test-secret-key-for-tests-32chars!!"))


async def _seed_tenant(mock_db, *, email: str = "tenant@example.com", password: str = "correct-horse") -> None:
    await UserRepository(mock_db).create(
        UserCreate(
            role=UserRole.TENANT,
            name="Tenant One",
            email=email,
            hashed_password=await hash_password(password),
        )
    )


class TestLoginIssuesRefreshToken:
    async def test_native_login_returns_refresh_token_and_expires_in(self, mock_db):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)

        result = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )

        assert result["access_token"]
        assert result["refresh_token"]
        assert isinstance(result["expires_in"], int) and result["expires_in"] > 0

    async def test_refresh_token_persisted_in_user_refresh_tokens_collection(self, mock_db):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)

        result = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )

        stored = await mock_db["userRefreshTokens"].find_one({"token_id": _stored_token_id(result["refresh_token"])})
        assert stored["revoked"] is False
        assert stored["claims"]["role"] == "tenant"


class TestRefreshSuccess:
    async def test_rotation_returns_new_pair_and_revokes_old(self, mock_db):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)
        issued = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )
        old_refresh = issued["refresh_token"]

        result = await service.refresh(old_refresh)

        assert set(result.keys()) == {"access_token", "refresh_token", "expires_in", "token_type"}
        assert result["refresh_token"] != old_refresh

        old_doc = await mock_db["userRefreshTokens"].find_one({"token_id": _stored_token_id(old_refresh)})
        assert old_doc["revoked"] is True

        new_doc = await mock_db["userRefreshTokens"].find_one({"token_id": _stored_token_id(result["refresh_token"])})
        assert new_doc["revoked"] is False


class TestRefreshUnknownOrInactiveOwner:
    async def test_inactive_user_rejected_at_refresh(self, mock_db):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)
        issued = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )

        await mock_db["users"].update_one({"email": "tenant@example.com"}, {"$set": {"is_active": False}})

        with pytest.raises(AppError) as exc_info:
            await service.refresh(issued["refresh_token"])
        assert exc_info.value.code == "TENANT_NOT_ALLOWED"
        assert exc_info.value.status_code == 403


class TestLoginAccountEnumeration:

    async def test_inactive_account_wrong_password_and_disabled_raise_same_error(self, mock_db):
        await _seed_tenant(mock_db)
        await mock_db["users"].update_one({"email": "tenant@example.com"}, {"$set": {"is_active": False}})
        service = AuthService(mock_db)

        with pytest.raises(UnauthorizedError) as wrong_password_exc:
            await service.login_unified(
                identifier="tenant@example.com", password="not-the-password", is_email=True
            )
        with pytest.raises(UnauthorizedError) as disabled_exc:
            await service.login_unified(
                identifier="tenant@example.com", password="correct-horse", is_email=True
            )

        assert wrong_password_exc.value.message == disabled_exc.value.message
        assert wrong_password_exc.value.status_code == disabled_exc.value.status_code == 401

    async def test_inactive_phone_login_wrong_password_and_disabled_raise_same_error(self, mock_db):
        await UserRepository(mock_db).create(
            UserCreate(
                role=UserRole.TEACHER,
                name="Teacher",
                phone="+15550002222",
                hashed_password=await hash_password("teacher-pass"),
                is_active=False,
            )
        )
        service = AuthService(mock_db)

        with pytest.raises(UnauthorizedError) as wrong_password_exc:
            await service.login_by_phone("+15550002222", "not-the-password")
        with pytest.raises(UnauthorizedError) as disabled_exc:
            await service.login_by_phone("+15550002222", "teacher-pass")

        assert wrong_password_exc.value.message == disabled_exc.value.message
        assert wrong_password_exc.value.status_code == disabled_exc.value.status_code == 401


class TestSchoolAdminAndPhoneLoginAlsoIssueRefreshTokens:
    async def test_school_admin_login_returns_refresh_token(self, mock_db):
        await UserRepository(mock_db).create(
            UserCreate(
                role=UserRole.SCHOOL_ADMIN,
                name="Admin",
                email="admin@example.com",
                hashed_password=await hash_password("admin-pass"),
                school_id="school-1",
                tenant_id="tenant-1",
            )
        )
        service = AuthService(mock_db)

        result = await service.login_unified(
            identifier="admin@example.com", password="admin-pass", is_email=True
        )

        assert result["access_token"]
        assert result["refresh_token"]
        assert isinstance(result["expires_in"], int)

    async def test_phone_login_returns_refresh_token(self, mock_db):
        await UserRepository(mock_db).create(
            UserCreate(
                role=UserRole.TEACHER,
                name="Teacher",
                phone="+15550001111",
                hashed_password=await hash_password("teacher-pass"),
            )
        )
        service = AuthService(mock_db)

        result = await service.login_by_phone("+15550001111", "teacher-pass")

        assert result["access_token"]
        assert result["refresh_token"]
        assert isinstance(result["expires_in"], int)


class TestLogoutRevocation:
    async def test_consumed_token_replay_still_triggers_reuse_alarm(self, mock_db, caplog):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)
        issued = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )
        await service.refresh(issued["refresh_token"])

        with caplog.at_level("WARNING"):
            with pytest.raises(UnauthorizedError):
                await service.refresh(issued["refresh_token"])

        assert any(
            record.__dict__.get("event", "") == "refresh_token_reuse_detected" for record in caplog.records
        )

    async def test_logout_by_refresh_token_revokes_other_family_tokens(self, mock_db, caplog):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)
        issued = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )
        rotated = await service.refresh(issued["refresh_token"])

        await service.logout_by_refresh_token(rotated["refresh_token"])

        active_doc = await mock_db["userRefreshTokens"].find_one({"token_id": _stored_token_id(rotated["refresh_token"])})
        assert active_doc["revoked"] is True
        assert active_doc["revoked_reason"] == "logout"

        with caplog.at_level("WARNING"):
            with pytest.raises(UnauthorizedError):
                await service.refresh(rotated["refresh_token"])

        assert not any(
            record.__dict__.get("event", "") == "refresh_token_reuse_detected" for record in caplog.records
        )

    async def test_logout_by_refresh_token_with_expired_token_is_a_noop(self, mock_db, caplog):
        await _seed_tenant(mock_db)
        service = AuthService(mock_db)
        issued = await service.login_unified(
            identifier="tenant@example.com", password="correct-horse", is_email=True
        )
        await mock_db["userRefreshTokens"].update_one(
            {"token_id": _stored_token_id(issued["refresh_token"])},
            {"$set": {"expires_at": datetime.now(tz=UTC) - timedelta(days=1)}},
        )

        with caplog.at_level("WARNING"):
            await service.logout_by_refresh_token(issued["refresh_token"])

        assert not any(
            record.__dict__.get("event", "") == "refresh_token_reuse_detected" for record in caplog.records
        )

    async def test_logout_by_refresh_token_with_unknown_token_is_a_noop(self, mock_db):
        service = AuthService(mock_db)

        await service.logout_by_refresh_token("not-a-real-refresh-token")

        assert await mock_db["userRefreshTokens"].count_documents({}) == 0






class TestRefreshRebuildsAuthorizationClaims:
    async def test_refresh_uses_current_role_tenant_and_school_not_stale_token_claims(self, mock_db):
        settings = Settings(secret_key="test-secret-key-for-tests-32chars!!")
        user_repo = UserRepository(mock_db)
        user = await user_repo.create(
            UserCreate(
                role=UserRole.SCHOOL_ADMIN,
                name="School Admin One",
                email="admin@example.com",
                hashed_password=await hash_password("correct-horse"),
                tenant_id="tenant-old",
                school_id="school-old",
            )
        )
        service = AuthService(mock_db)

        issued = await service.login_unified(
            identifier="admin@example.com", password="correct-horse", is_email=True
        )
        original_payload = _decode_access_token(issued["access_token"], settings)
        assert original_payload["role"] == "school_admin"
        assert original_payload["tenant_id"] == "tenant-old"
        assert original_payload["school_id"] == "school-old"

        await user_repo.update(
            user.id,
            {"role": UserRole.TENANT, "tenant_id": "tenant-new", "school_id": "school-new"},
        )

        rotated = await service.refresh(issued["refresh_token"])
        rotated_payload = _decode_access_token(rotated["access_token"], settings)

        assert rotated_payload["role"] == "tenant"
        assert rotated_payload["tenant_id"] == "tenant-new"
        assert rotated_payload["school_id"] == "school-new"

        twice_rotated = await service.refresh(rotated["refresh_token"])
        twice_rotated_payload = _decode_access_token(twice_rotated["access_token"], settings)

        assert twice_rotated_payload["role"] == "tenant"
        assert twice_rotated_payload["tenant_id"] == "tenant-new"
        assert twice_rotated_payload["school_id"] == "school-new"


class TestJourneyIdentity:
    async def _teacher(self, mock_db, **overrides):
        fields = {
            "role": UserRole.TEACHER,
            "name": "Teach",
            "phone": "9000000001",
            "email": "Teach@Example.com",
            "school_id": "school-1",
            "hashed_password": await hash_password("teacher-pass"),
        }
        return await UserRepository(mock_db).create(UserCreate(**{**fields, **overrides}))

    async def test_login_by_phone_and_case_insensitive_email_returns_contract_shape(self, mock_db):
        teacher = await self._teacher(mock_db)
        for identifier in ("9000000001", "teach@example.com"):
            response = await journey_login(
                JourneyLoginRequest(identifier=f" {identifier} ", secret="teacher-pass"),
                AuthService(mock_db),
            )
            body = response.model_dump(by_alias=True, exclude_none=True)
            assert body["data"]["user"] == {"id": str(teacher.id), "name": "Teach", "phone": "9000000001",
                "profile": {"teacher": {"grades": [], "subjects": []}},
            }
            assert body["data"]["permissions"] == [
                {"permission": "agentic.journey.use", "scopeType": "SCHOOL", "dep": "school-1"}
            ]
            assert body["data"]["token"]
        assert await mock_db["userRefreshTokens"].count_documents({}) == 0

    async def test_login_refuses_wrong_password_with_no_hint(self, mock_db):
        await self._teacher(mock_db)
        with pytest.raises(UnauthorizedError, match="Invalid credentials"):
            await AuthService(mock_db).login_teacher("9000000001", "wrong-pass")

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"is_active": False}, "ACCOUNT_OFF"),
            ({"role": UserRole.CONTENT_CREATOR}, "NOT_A_TEACHER"),
            ({"role": UserRole.TEXTBOOK_REMEDIATION_VOLUNTEER}, "NOT_A_TEACHER"),
        ],
    )
    async def test_login_tells_inactive_and_non_teacher_what_to_do(self, mock_db, overrides, code):
        await self._teacher(mock_db, **overrides)
        with pytest.raises(AppError) as exc:
            await AuthService(mock_db).login_teacher("9000000001", "teacher-pass")
        assert exc.value.code == code

    async def test_me_refuses_inactive_teacher(self, mock_db):
        inactive = await self._teacher(mock_db, is_active=False)
        with pytest.raises(UnauthorizedError):
            await journey_me({"sub": str(inactive.id)}, AuthService(mock_db))

    async def test_logout_leaves_web_app_sessions_active(self, mock_db):
        teacher = await self._teacher(mock_db)
        await AuthService(mock_db).login_by_phone("9000000001", "teacher-pass")
        assert (await journey_logout()).success is True
        assert await mock_db["userRefreshTokens"].count_documents({"owner_id": str(teacher.id), "revoked": False}) == 1
