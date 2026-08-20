"""
Extended controller integration tests.

Covers: auth_controller (tenant), school/classroom endpoints,
        users_controller, content_controller basics.
"""

from __future__ import annotations

import http.cookiejar
import os
import urllib.request
from datetime import UTC, datetime, timedelta

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-integration-tests-32ch")
os.environ.setdefault("APP_MODE", "api")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("MONGO_DB_CONNECTION_STRING", "")
os.environ.setdefault("DB_CONNECTION", "")

import pytest
import pytest_asyncio
from bson import ObjectId
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models.user import UserRole
from app.platform.auth.dependencies import get_db
from app.platform.auth.hashing import hash_password, verify_password
from app.platform.auth.jwt import create_access_token
from tests.support.mongomock_async import AsyncMongoMockClient


def _cookie_would_be_sent(set_cookie_header: str, path: str) -> bool:
    class _FakeResponse:
        def info(self):
            return self

        def get_all(self, name, default=None):
            return [set_cookie_header] if name.lower() == "set-cookie" else default

    jar = http.cookiejar.CookieJar()
    jar.extract_cookies(_FakeResponse(), urllib.request.Request(f"https://testserver{path}"))
    out_req = urllib.request.Request(f"https://testserver{path}")
    jar.add_cookie_header(out_req)
    return out_req.has_header("Cookie")

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def mock_db():
    client = AsyncMongoMockClient()
    db = client["seeds_test_ext"]
    yield db
    await client.close()


@pytest_asyncio.fixture
async def client(mock_db):
    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


_TENANT_ID = str(ObjectId())
_SCHOOL_ID = str(ObjectId())


async def _seed_teacher(mock_db, email="teacher@ext.com", password="pass1234", tenant_id=_TENANT_ID):
    doc = {
        "role": UserRole.TEACHER.value,
        "name": "Ext Teacher",
        "email": email,
        "hashed_password": await hash_password(password),
        "tenant_id": tenant_id,
        "school_id": _SCHOOL_ID,
        "is_active": True,
    }
    result = await mock_db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


async def _seed_school(mock_db, email="admin@school.com", password="adminpass123", tenant_id=_TENANT_ID):
    """Seed a school_admin user — schools are school_admin users in 'users', not a separate collection."""
    doc = {
        "role": UserRole.SCHOOL_ADMIN.value,
        "name": "Test School",
        "email": email,
        "hashed_password": await hash_password(password),
        "tenant_id": ObjectId(tenant_id) if ObjectId.is_valid(tenant_id) else tenant_id,
        "is_active": True,
    }
    result = await mock_db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    # A school_admin's own school_id self-references its user id (ObjectId, matching
    # how UserRepository.create()/update() coerce tenant_id/school_id on write).
    await mock_db["users"].update_one(
        {"_id": result.inserted_id}, {"$set": {"school_id": result.inserted_id}}
    )
    doc["school_id"] = doc["_id"]
    return doc


async def _seed_tenant(mock_db, email="tenant@ext.com", password="tenantpass"):
    doc = {
        "role": UserRole.TENANT.value,
        "name": "Ext Tenant",
        "email": email,
        "tenant_name": "Ext Org",
        "hashed_password": await hash_password(password),
        "is_active": True,
    }
    result = await mock_db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def _teacher_token(user_id, tenant_id=_TENANT_ID, school_id=_SCHOOL_ID):
    return create_access_token({"sub": user_id, "role": "teacher", "tenant_id": tenant_id, "school_id": school_id})


def _tenant_token(user_id):
    return create_access_token({"sub": user_id, "role": "tenant", "tenant_id": user_id})


# ---------------------------------------------------------------------------
# Auth controller — tenant endpoints
# ---------------------------------------------------------------------------


class TestTenantAuth:
    @pytest.mark.asyncio
    async def test_tenant_register_success(self, client, mock_db):
        resp = await client.post("/tenant/register", json={
            "email": "newt@ext.com",
            "password": "tenantpass",
            "tenant_name": "New Org",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "newt@ext.com"
        assert "hashed_password" not in data

    @pytest.mark.asyncio
    async def test_tenant_login_success(self, client, mock_db):
        await _seed_tenant(mock_db)
        resp = await client.post("/auth/login", json={
            "identifier": "tenant@ext.com",
            "password": "tenantpass",
        })
        assert resp.status_code == 200
        assert "token" in resp.json()

    @pytest.mark.asyncio
    async def test_tenant_login_wrong_password(self, client, mock_db):
        await _seed_tenant(mock_db)
        resp = await client.post("/auth/login", json={
            "identifier": "tenant@ext.com",
            "password": "wrongpass",
        })
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_tenant_me_requires_auth(self, client, mock_db):
        resp = await client.get("/tenant/me")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_tenant_me_with_token(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/tenant/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "tenant@ext.com"
        assert "tenant_name" in data

    @pytest.mark.asyncio
    async def test_tenant_logout_without_refresh_cookie_is_safe(self, client, mock_db):
        resp = await client.post("/tenant/logout")
        assert resp.status_code == 200
        assert "refresh_token=" in resp.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_tenant_logout_revokes_refresh_session(self, client, mock_db):
        await _seed_tenant(mock_db, email="tenantlogout@ext.com")
        login_resp = await client.post("/auth/login", json={
            "identifier": "tenantlogout@ext.com",
            "password": "tenantpass",
        })
        assert login_resp.status_code == 200

        resp = await client.post("/tenant/logout")
        assert resp.status_code == 200

        refresh_resp = await client.post("/auth/token/refresh")
        assert refresh_resp.status_code == 401

    @pytest.mark.asyncio
    async def test_tenant_logout_with_reused_refresh_token_is_rejected(self, client, mock_db):
        await _seed_tenant(mock_db, email="tenantreuse@ext.com")
        login_resp = await client.post("/auth/login", json={
            "identifier": "tenantreuse@ext.com",
            "password": "tenantpass",
        })
        assert login_resp.status_code == 200
        stolen_refresh_token = login_resp.cookies.get("refresh_token")

        client.cookies.set("refresh_token", stolen_refresh_token)
        refresh_resp = await client.post("/auth/token/refresh")
        assert refresh_resp.status_code == 200

        client.cookies.set("refresh_token", stolen_refresh_token)
        resp = await client.post("/tenant/logout")

        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_refresh_cookie_path_covers_teacher_tenant_and_auth_routes(self, client, mock_db):
        await _seed_tenant(mock_db, email="cookiepath@ext.com")
        login_resp = await client.post("/auth/login", json={
            "identifier": "cookiepath@ext.com",
            "password": "tenantpass",
        })
        assert login_resp.status_code == 200
        set_cookie = login_resp.headers["set-cookie"]

        for path in ("/auth/token/refresh", "/teacher/logout", "/tenant/logout"):
            assert _cookie_would_be_sent(set_cookie, path), f"refresh cookie not sent to {path}"

    @pytest.mark.asyncio
    async def test_tenant_names_public(self, client, mock_db):
        tenant = await _seed_tenant(mock_db, email="t1@t.com")
        resp = await client.get("/tenant/names")
        assert resp.status_code == 200
        assert resp.json() == [{"id": tenant["_id"], "name": "Ext Tenant"}]

    @pytest.mark.asyncio
    async def test_teacher_me_returns_profile(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/teacher/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "teacher@ext.com"
        assert "hashed_password" not in data

    @pytest.mark.asyncio
    async def test_teacher_logout_success(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.post("/teacher/logout", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_teacher_logout_with_expired_access_token_still_revokes_session(self, client, mock_db):
        teacher = await _seed_teacher(mock_db, email="expired@ext.com")
        await mock_db["users"].update_one(
            {"_id": ObjectId(teacher["_id"])}, {"$set": {"phone": "expired@ext.com"}}
        )
        login_resp = await client.post("/teacher/login", json={
            "phone_number": "expired@ext.com",
            "password": "pass1234",
        })
        assert login_resp.status_code == 200

        expired_token = create_access_token(
            {"sub": login_resp.json()["user"]["id"], "role": "teacher", "tenant_id": _TENANT_ID},
            expires_delta=timedelta(seconds=-60),
        )
        resp = await client.post(
            "/teacher/logout", headers={"Authorization": f"Bearer {expired_token}"}
        )
        assert resp.status_code == 200

        refresh_resp = await client.post("/auth/token/refresh")
        assert refresh_resp.status_code == 401

    @pytest.mark.asyncio
    async def test_teacher_logout_without_refresh_cookie_is_safe(self, client, mock_db):
        teacher = await _seed_teacher(mock_db, email="nocookie@ext.com")
        token = _teacher_token(teacher["_id"])
        resp = await client.post("/teacher/logout", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert "refresh_token=" in resp.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_school_admin_login(self, client, mock_db):
        await _seed_school(mock_db, email="admin@school.com", password="adminpass123")
        resp = await client.post("/auth/login", json={
            "identifier": "admin@school.com",
            "password": "adminpass123",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "token" in data
        assert "user" in data

    @pytest.mark.asyncio
    async def test_school_admin_me(self, client, mock_db):
        school = await _seed_school(mock_db, email="admin2@school.com", tenant_id=_TENANT_ID)
        token = create_access_token({
            "sub": school["_id"],
            "role": "school_admin",
            "school_id": school["_id"],
            "tenant_id": _TENANT_ID,
        })
        resp = await client.get("/school/admin/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert "email" in data
        assert "name" in data



class TestContentAggregatorAuth:
    @pytest.mark.asyncio
    async def test_issue_token_sets_no_store_headers(self, client, mock_db):
        await mock_db["integrationClients"].insert_one(
            {
                "client_id": "partner-1",
                "client_secret_hash": await hash_password("super-secret"),
                "name": "Partner One",
                "tenant_ids": ["tenant-a"],
                "allowed_scopes": ["content:read"],
                "status": "active",
                "created_by": "admin-1",
                "created_at": datetime.now(tz=UTC),
                "updated_at": datetime.now(tz=UTC),
            }
        )
        resp = await client.post(
            "/v1/auth/token",
            json={
                "client_id": "partner-1",
                "client_secret": "super-secret",
            },
        )
        assert resp.status_code == 200
        assert resp.headers["cache-control"] == "no-store"
        assert resp.headers["pragma"] == "no-cache"

    @pytest.mark.asyncio
    async def test_refresh_token_sets_no_store_headers(self, client, mock_db):
        await mock_db["integrationClients"].insert_one(
            {
                "client_id": "partner-1",
                "client_secret_hash": await hash_password("super-secret"),
                "name": "Partner One",
                "tenant_ids": ["tenant-a"],
                "allowed_scopes": ["content:read"],
                "status": "active",
                "created_by": "admin-1",
                "created_at": datetime.now(tz=UTC),
                "updated_at": datetime.now(tz=UTC),
            }
        )
        issued = await client.post(
            "/v1/auth/token",
            json={
                "client_id": "partner-1",
                "client_secret": "super-secret",
            },
        )
        resp = await client.post(
            "/v1/auth/token/refresh",
            json={"refresh_token": issued.json()["refresh_token"]},
        )
        assert resp.status_code == 200
        assert resp.headers["cache-control"] == "no-store"
        assert resp.headers["pragma"] == "no-cache"

    @pytest.mark.asyncio
    async def test_issue_token_rejects_missing_client_secret(self, client, mock_db):
        resp = await client.post(
            "/v1/auth/token",
            json={
                "client_id": "partner-1",
            },
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_issue_token_invalid_client_returns_401(self, client, mock_db):
        resp = await client.post(
            "/v1/auth/token",
            json={
                "client_id": "does-not-exist",
                "client_secret": "whatever",
            },
        )
        assert resp.status_code == 401
        assert resp.json()["code"] == "UNAUTHORIZED"

    @pytest.mark.asyncio
    async def test_refresh_token_invalid_token_returns_401(self, client, mock_db):
        await mock_db["integrationClients"].insert_one(
            {
                "client_id": "partner-1",
                "client_secret_hash": await hash_password("super-secret"),
                "name": "Partner One",
                "tenant_ids": ["tenant-a"],
                "allowed_scopes": ["content:read"],
                "status": "active",
                "created_by": "admin-1",
                "created_at": datetime.now(tz=UTC),
                "updated_at": datetime.now(tz=UTC),
            }
        )
        resp = await client.post(
            "/v1/auth/token/refresh",
            json={"refresh_token": "does-not-exist"},
        )
        assert resp.status_code == 401
        assert resp.json()["code"] == "UNAUTHORIZED"


# ---------------------------------------------------------------------------
# School controller
# ---------------------------------------------------------------------------


class TestSchoolController:
    @pytest.mark.asyncio
    async def test_create_school_success(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.post("/school", json={
            "name": "My School",
            "email": "school@ext.com",
            "password": "schoolpass123",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 201

    @pytest.mark.asyncio
    async def test_list_schools_empty(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/school", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.asyncio
    async def test_get_school_not_found(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/school/nonexistent123", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_create_classroom(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.post("/class", json={
            "name": "Class 5A",
            "students": ["s1"],
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_list_classes_for_school(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/class?schoolId=s1", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Users controller
# ---------------------------------------------------------------------------


class TestUsersController:
    @pytest.mark.asyncio
    async def test_get_student_list(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/student", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_participants_requires_auth(self, client, mock_db):
        """Security invariant: GET /user/participants must require authentication."""
        resp = await client.get("/user/participants")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_participants_returns_list(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/user/participants", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


# ---------------------------------------------------------------------------
# Content controller
# ---------------------------------------------------------------------------


class TestContentController:
    @pytest.mark.asyncio
    async def test_list_content_requires_auth(self, client, mock_db):
        resp = await client.get("/content")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_list_content_with_token(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        # Content endpoint returns paginated response with 'data' key
        data = resp.json()
        assert "data" in data or isinstance(data, list)

    @pytest.mark.asyncio
    async def test_create_content_requires_auth(self, client, mock_db):
        resp = await client.post("/content", json={"title": "Test"})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_get_content_not_found(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content/nonexistent123", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Audit controller
# ---------------------------------------------------------------------------


class TestAuditController:
    @pytest.mark.asyncio
    async def test_get_logs_by_user_requires_auth(self, client, mock_db):
        """GET /log/{user_id} requires auth."""
        resp = await client.get("/log/someuserid")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_get_logs_by_user_with_token(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get(f"/log/{teacher['_id']}", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.asyncio
    async def test_create_log_entries(self, client, mock_db):
        """POST /log accepts a JSON array."""
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.post("/log", json=[{
            "user": teacher["_id"],
            "log_text": "test action",
            "time": "12:00",
            "priority": 1,
        }], headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_create_log_entries_over_cap_rejected(self, client, mock_db):
        """POST /log with more than the cap returns 413."""
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        payload = [{
            "user": teacher["_id"],
            "log_text": "test action",
            "time": "12:00",
            "priority": 1,
        }] * 101
        resp = await client.post("/log", json=payload, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 413

    @pytest.mark.asyncio
    async def test_get_logs_by_user_limit_clamped(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get(
            f"/log/{teacher['_id']}?limit=5000", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


# ---------------------------------------------------------------------------
# Tenant dashboard and analytics
# ---------------------------------------------------------------------------


class TestTenantDashboard:
    @pytest.mark.asyncio
    async def test_dashboard_requires_tenant(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/tenant/dashboard", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_dashboard_success(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/tenant/dashboard", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert "statistics" in data

    @pytest.mark.asyncio
    async def test_change_password_success(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.post("/tenant/change-password", json={
            "current_password": "tenantpass",
            "new_password": "newSecurePass123",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        stored = await mock_db["users"].find_one({"_id": ObjectId(tenant["_id"])})
        assert await verify_password("newSecurePass123", stored["hashed_password"])

    @pytest.mark.asyncio
    async def test_change_password_missing_current_password_rejected(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.post("/tenant/change-password", json={
            "new_password": "newSecurePass123",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_change_password_wrong_current_rejected(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.post("/tenant/change-password", json={
            "current_password": "wrongpass",
            "new_password": "newSecurePass123",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401
        stored = await mock_db["users"].find_one({"_id": ObjectId(tenant["_id"])})
        assert stored["hashed_password"] == tenant["hashed_password"]

    @pytest.mark.asyncio
    async def test_school_admin_has_no_change_password_route(self, client, mock_db):
        resp = await client.post("/school/admin/change-password", json={
            "current_password": "whatever",
            "new_password": "newSecurePass123",
        })
        assert resp.status_code == 404
