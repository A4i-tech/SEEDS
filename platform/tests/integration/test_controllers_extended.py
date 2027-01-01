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
        "tenant_id": ObjectId(tenant_id),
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
        student = await mock_db["users"].insert_one(
            {"role": UserRole.STUDENT.value, "name": "Ext Student", "school_id": _SCHOOL_ID}
        )
        resp = await client.post("/class", json={
            "name": "Class 5A",
            "students": [str(student.inserted_id)],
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


# ---------------------------------------------------------------------------
# Co-admin: several admins on one tenant
# ---------------------------------------------------------------------------


async def _seed_co_admin(mock_db, owner_id, email="coadmin@ext.com", password="coadminpass"):
    doc = {
        "role": UserRole.CO_ADMIN.value,
        "name": "Ext Co-admin",
        "email": email,
        "hashed_password": await hash_password(password),
        "tenant_id": ObjectId(owner_id),
        "is_active": True,
    }
    result = await mock_db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def _co_admin_token(user_id, owner_id):
    return create_access_token({"sub": user_id, "role": "co_admin", "tenant_id": owner_id})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


class TestCoAdmin:
    @pytest.mark.asyncio
    async def test_co_admin_login_returns_role_and_owner_tenant(self, client, mock_db):
        import base64
        import json

        owner = await _seed_tenant(mock_db)
        await _seed_co_admin(mock_db, owner["_id"])

        resp = await client.post("/auth/login", json={"identifier": "coadmin@ext.com", "password": "coadminpass"})

        assert resp.status_code == 200
        payload = resp.json()["token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        assert claims["role"] == "co_admin"
        assert claims["tenant_id"] == owner["_id"]

    @pytest.mark.asyncio
    async def test_co_admin_refresh_keeps_role_and_tenant(self, client, mock_db):
        import base64
        import json

        owner = await _seed_tenant(mock_db)
        await _seed_co_admin(mock_db, owner["_id"])
        login_resp = await client.post(
            "/auth/login", json={"identifier": "coadmin@ext.com", "password": "coadminpass"}
        )
        client.cookies.set("refresh_token", login_resp.cookies.get("refresh_token"))

        resp = await client.post("/auth/token/refresh")

        assert resp.status_code == 200
        payload = resp.json()["access_token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        assert (claims["role"], claims["tenant_id"]) == ("co_admin", owner["_id"])

    @pytest.mark.asyncio
    async def test_inactive_co_admin_cannot_login(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])
        await mock_db["users"].update_one({"_id": ObjectId(co_admin["_id"])}, {"$set": {"is_active": False}})

        resp = await client.post("/auth/login", json={"identifier": "coadmin@ext.com", "password": "coadminpass"})

        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_owner_creates_co_admin(self, client, mock_db):
        owner = await _seed_tenant(mock_db)

        resp = await client.post(
            "/tenant/co-admins",
            json={"name": "New Admin", "email": "new@ext.com", "password": "longenough1"},
            headers=_bearer(_tenant_token(owner["_id"])),
        )

        assert resp.status_code == 201
        assert resp.json()["role"] == "co_admin"
        assert "hashed_password" not in resp.json()
        stored = await mock_db["users"].find_one({"email": "new@ext.com"})
        assert stored["tenant_id"] == ObjectId(owner["_id"])

    @pytest.mark.asyncio
    async def test_duplicate_co_admin_email_is_conflict(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        body = {"name": "New Admin", "email": "tenant@ext.com", "password": "longenough1"}

        resp = await client.post("/tenant/co-admins", json=body, headers=_bearer(_tenant_token(owner["_id"])))

        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_owner_lists_only_own_co_admins(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        other = await _seed_tenant(mock_db, email="other@ext.com")
        await _seed_co_admin(mock_db, owner["_id"], email="mine@ext.com")
        await _seed_co_admin(mock_db, other["_id"], email="theirs@ext.com")

        resp = await client.get("/tenant/co-admins", headers=_bearer(_tenant_token(owner["_id"])))

        assert resp.status_code == 200
        assert [u["email"] for u in resp.json()] == ["mine@ext.com"]

    @pytest.mark.asyncio
    async def test_co_admin_cannot_manage_co_admins(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])
        headers = _bearer(_co_admin_token(co_admin["_id"], owner["_id"]))

        created = await client.post(
            "/tenant/co-admins",
            json={"name": "Third", "email": "third@ext.com", "password": "longenough1"},
            headers=headers,
        )
        listed = await client.get("/tenant/co-admins", headers=headers)

        assert (created.status_code, listed.status_code) == (403, 403)

    @pytest.mark.asyncio
    async def test_co_admin_registers_volunteer_under_owner(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])

        created = await client.post(
            "/tenant/volunteers",
            json={"name": "Vol", "email": "vol@ext.com", "password": "longenough1"},
            headers=_bearer(_co_admin_token(co_admin["_id"], owner["_id"])),
        )
        owner_list = await client.get("/tenant/volunteers", headers=_bearer(_tenant_token(owner["_id"])))
        co_admin_list = await client.get(
            "/tenant/volunteers", headers=_bearer(_co_admin_token(co_admin["_id"], owner["_id"]))
        )

        assert created.status_code == 201
        assert [u["email"] for u in owner_list.json()] == ["vol@ext.com"]
        assert [u["email"] for u in co_admin_list.json()] == ["vol@ext.com"]

    @pytest.mark.asyncio
    async def test_co_admin_registers_school_under_owner(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])
        headers = _bearer(_co_admin_token(co_admin["_id"], owner["_id"]))

        created = await client.post(
            "/school", json={"name": "S1", "email": "s1@ext.com", "password": "longenough1"}, headers=headers
        )
        school_id = created.json()["id"]
        owner_list = await client.get("/school", headers=_bearer(_tenant_token(owner["_id"])))
        owner_get = await client.get(f"/school/{school_id}", headers=_bearer(_tenant_token(owner["_id"])))
        co_admin_get = await client.get(f"/school/{school_id}", headers=headers)
        co_admin_patch = await client.patch(f"/school/{school_id}", json={"name": "S1b"}, headers=headers)
        co_admin_delete = await client.delete(f"/school/{school_id}", headers=headers)

        assert created.status_code == 201
        assert [s["id"] for s in owner_list.json()] == [school_id]
        assert (owner_get.status_code, co_admin_get.status_code) == (200, 200)
        assert co_admin_patch.status_code == 200
        assert co_admin_delete.status_code == 200

    @pytest.mark.asyncio
    async def test_co_admin_projects_belong_to_owner(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])

        created = await client.post(
            "/projects", json={"name": "P1"}, headers=_bearer(_co_admin_token(co_admin["_id"], owner["_id"]))
        )
        owner_list = await client.get("/projects", headers=_bearer(_tenant_token(owner["_id"])))

        assert created.status_code == 200
        assert [p["name"] for p in owner_list.json()] == ["P1"]

    @pytest.mark.asyncio
    async def test_tenant_dashboard_for_co_admin_is_owners_and_ignores_co_admins(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        co_admin = await _seed_co_admin(mock_db, owner["_id"])
        await client.post(
            "/school",
            json={"name": "S1", "email": "s1@ext.com", "password": "longenough1"},
            headers=_bearer(_tenant_token(owner["_id"])),
        )

        resp = await client.get(
            "/tenant/dashboard", headers=_bearer(_co_admin_token(co_admin["_id"], owner["_id"]))
        )

        assert resp.status_code == 200
        assert len(resp.json()["schools"]) == 1

    @pytest.mark.asyncio
    async def test_tenant_token_without_tenant_claim_still_scopes_to_itself(self, client, mock_db):
        owner = await _seed_tenant(mock_db)
        headers = _bearer(create_access_token({"sub": owner["_id"], "role": "tenant"}))

        created = await client.post(
            "/school", json={"name": "S1", "email": "s1@ext.com", "password": "longenough1"}, headers=headers
        )
        listed = await client.get("/school", headers=headers)
        volunteers = await client.get("/tenant/volunteers", headers=headers)

        assert created.status_code == 201
        assert len(listed.json()) == 1
        assert volunteers.status_code == 200
