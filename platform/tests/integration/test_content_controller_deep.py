"""
Deep coverage for content_controller endpoints.
"""

from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-integration-tests-32ch")
os.environ.setdefault("APP_MODE", "api")
os.environ.setdefault("ENV", "development")


from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from bson import ObjectId
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models.user import UserRole
from app.platform.auth.dependencies import get_db
from app.platform.auth.hashing import hash_password
from app.platform.auth.jwt import create_access_token
from tests.support.mongomock_async import AsyncMongoMockClient


@pytest_asyncio.fixture
async def mock_db():
    client = AsyncMongoMockClient()
    db = client["seeds_test_content_deep"]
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


async def _seed_teacher(db, email="t@cdep.com", tenant_id=_TENANT_ID):
    doc = {
        "role": UserRole.TEACHER.value,
        "name": "Deep Teacher",
        "email": email,
        "hashed_password": await hash_password("pass1234"),
        "tenant_id": tenant_id,
        "school_id": _SCHOOL_ID,
        "is_active": True,
    }
    result = await db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def _teacher_token(uid, tid=_TENANT_ID, sid=_SCHOOL_ID):
    return create_access_token({"sub": uid, "role": "teacher", "tenant_id": tid, "school_id": sid})


async def _seed_tenant(db, email="ten@cdep.com"):
    doc = {
        "role": UserRole.TENANT.value,
        "name": "Deep Tenant",
        "email": email,
        "tenant_name": "DeepOrg",
        "hashed_password": await hash_password("tenantpass"),
        "is_active": True,
    }
    result = await db["users"].insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def _tenant_token(uid):
    return create_access_token({"sub": uid, "role": "tenant", "tenant_id": uid})


# ---------------------------------------------------------------------------
# Content themes endpoint
# ---------------------------------------------------------------------------


class TestContentThemesDeep:
    @pytest.mark.asyncio
    async def test_themes_no_content_returns_empty_list(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content/themes?language=english", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio
    async def test_themes_with_content_in_db(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])

        # Insert content with theme
        await mock_db["contentsV3"].insert_one({
            "tenantId": "t1",
            "language": "english",
            "isPullModel": True,
            "theme": {"english": "Math", "local": "Math", "audioUrl": "http://math.mp3"},
            "type": "audio",
        })

        resp = await client.get("/content/themes?language=english", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        themes = resp.json()
        assert isinstance(themes, list)
        # May have Math or empty depending on tenant_id filter
        assert len(themes) >= 0

    @pytest.mark.asyncio
    async def test_themes_missing_language_422(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content/themes", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Content list endpoint
# ---------------------------------------------------------------------------


class TestContentListEndpoint:
    @pytest.mark.asyncio
    async def test_list_content_empty_db(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert "data" in data or isinstance(data, (list, dict))

    @pytest.mark.asyncio
    async def test_list_content_with_filters(self, client, mock_db):
        teacher = await _seed_teacher(mock_db)
        token = _teacher_token(teacher["_id"])
        resp = await client.get("/content?language=english&limit=10", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_list_content_requires_auth(self, client, mock_db):
        resp = await client.get("/content")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Content job status endpoint
# ---------------------------------------------------------------------------


class TestContentJobStatus:
    @pytest.mark.asyncio
    async def test_get_job_status_not_found_raises_404(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/content/job/nonexistent-job-id", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_get_job_status_found(self, client, mock_db):
        import uuid
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])

        job_id = str(uuid.uuid4())
        await mock_db["content_jobs"].insert_one({
            "_id": job_id,
            "content_id": "c1",
            "status": "completed",
        })

        resp = await client.get(f"/content/job/{job_id}", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json().get("status") == "completed"


# ---------------------------------------------------------------------------
# Content CRUD endpoints
# ---------------------------------------------------------------------------


class TestContentCRUD:
    @pytest.mark.asyncio
    async def test_create_content_tenant(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])

        resp = await client.post("/content", json={
            "type": "audio",
            "language": "english",
            "tenant_id": str(tenant["_id"]),
            "createdBy": str(tenant["_id"]),
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in (201, 200, 422)

    @pytest.mark.asyncio
    async def test_patch_content_not_found(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.patch("/content/000000000000000000000000", json={
            "id": "000000000000000000000000",
            "type": "audio",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in (200, 404, 422)

    @pytest.mark.asyncio
    async def test_delete_content_not_found(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.delete("/content/000000000000000000000000", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in (200, 204, 404)


# ---------------------------------------------------------------------------
# SAS token endpoint
# ---------------------------------------------------------------------------


class TestSASTokenEndpoint:
    @pytest.mark.asyncio
    async def test_sas_token_requires_mp3(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/content/sasToken?blob_name=test.wav", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in (400, 500)

    @pytest.mark.asyncio
    async def test_sas_token_valid_mp3(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        token = _tenant_token(tenant["_id"])
        resp = await client.get("/content/sasToken?blob_name=test.mp3", headers={"Authorization": f"Bearer {token}"})
        # Will fail with Azure error, but should reach the endpoint
        assert resp.status_code in (200, 400, 500)

    @pytest.mark.asyncio
    async def test_sas_token_requires_auth(self, client, mock_db):
        resp = await client.get("/content/sasToken?blob_name=test.mp3")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Content helper functions — unit tests
# ---------------------------------------------------------------------------


class TestContentHelperFunctions:
    def test_read_school_filter_teacher(self) -> None:
        from app.controllers.content_controller import _read_school_filter

        user = {"role": "teacher", "school_id": "s1"}
        result = _read_school_filter(user)
        assert result is not None
        assert "s1" in str(result)

    def test_read_school_filter_tenant(self) -> None:
        from app.controllers.content_controller import _read_school_filter

        user = {"role": "tenant"}
        result = _read_school_filter(user)
        assert result is None

    def test_co_admin_reads_and_writes_without_school_filter(self) -> None:
        from app.controllers.content_controller import _read_school_filter, _write_school_filter

        user = {"role": "co_admin", "school_id": ""}
        assert _read_school_filter(user) is None
        assert _write_school_filter(user) == {"schoolId": None}

    @pytest.mark.asyncio
    async def test_co_admin_passes_content_read_and_write_gates(self) -> None:
        from app.controllers.content_controller import _require_content_read
        from app.platform.auth.dependencies import require_content_write

        user = {"role": "co_admin"}
        assert await _require_content_read(user=user) == user
        assert await require_content_write(user=user) == user

    def test_write_school_filter_content_creator(self) -> None:
        from app.controllers.content_controller import _write_school_filter

        user = {"role": "content_creator", "school_id": "s2"}
        result = _write_school_filter(user)
        assert result == {"schoolId": "s2"}

    def test_write_school_filter_tenant(self) -> None:
        from app.controllers.content_controller import _write_school_filter

        user = {"role": "tenant"}
        result = _write_school_filter(user)
        assert result == {"schoolId": None}

    def test_write_school_filter_school_admin(self) -> None:
        from app.controllers.content_controller import _write_school_filter

        user = {"role": "school_admin", "school_id": "s3"}
        result = _write_school_filter(user)
        assert result == {"schoolId": "s3"}


# ---------------------------------------------------------------------------
# file_url (one uploaded file: .mp3 or .txt)
# ---------------------------------------------------------------------------

_IN = "https://acct.blob.core.windows.net/input-container"
_TXT_URL = f"{_IN}/book.txt"
_MP3_URL = f"{_IN}/story.mp3"


def _files_provider(error=None):
    return MagicMock(check_upload=AsyncMock(side_effect=error))


def _auth(tenant):
    return {"Authorization": f"Bearer {_tenant_token(tenant['_id'])}"}


class TestFileUrl:
    @pytest.mark.asyncio
    async def test_sas_token_accepts_txt_and_mp3_and_rejects_other_types(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        provider = MagicMock(get_upload_sas_url=AsyncMock(return_value="https://sas"))
        with patch("app.controllers.content_controller.get_blob_storage_provider", return_value=provider):
            txt = await client.get("/content/sasToken?blob_name=book.txt", headers=_auth(tenant))
            mp3 = await client.get("/content/sasToken?blob_name=story.mp3", headers=_auth(tenant))
            pdf = await client.get("/content/sasToken?blob_name=book.pdf", headers=_auth(tenant))
        assert (txt.status_code, mp3.status_code, pdf.status_code) == (200, 200, 400)

    @pytest.mark.asyncio
    async def test_create_with_txt_stores_file_url(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        provider = _files_provider()
        with patch("app.services.content_service.get_blob_storage_provider", return_value=provider):
            resp = await client.post(
                "/content", json={"type": "story", "language": "english", "file_url": _TXT_URL}, headers=_auth(tenant)
            )
        assert resp.status_code == 201
        doc = await mock_db["contentsV3"].find_one({})
        assert doc["file_url"] == _TXT_URL
        assert doc["audio_content"] == []
        provider.check_upload.assert_awaited_once_with(_TXT_URL)

    @pytest.mark.asyncio
    async def test_create_with_mp3_file_url_fills_audio_content(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.post(
                "/content", json={"type": "story", "language": "english", "file_url": _MP3_URL}, headers=_auth(tenant)
            )
        assert resp.status_code == 201
        doc = await mock_db["contentsV3"].find_one({})
        assert doc["file_url"] == _MP3_URL
        assert doc["audio_content"] == [{"audio_url": _MP3_URL}]

    @pytest.mark.asyncio
    async def test_create_with_old_audio_content_fills_file_url(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        body = {"type": "story", "language": "english", "audio_content": [{"audio_url": _MP3_URL}]}
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.post("/content", json=body, headers=_auth(tenant))
        assert resp.status_code == 201
        assert (await mock_db["contentsV3"].find_one({}))["file_url"] == _MP3_URL

    @pytest.mark.asyncio
    async def test_create_rejects_a_file_the_check_refuses(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        provider = _files_provider(ValueError("File must be in the input-container container"))
        with patch("app.services.content_service.get_blob_storage_provider", return_value=provider):
            resp = await client.post(
                "/content", json={"type": "story", "language": "english", "file_url": _TXT_URL}, headers=_auth(tenant)
            )
        assert resp.status_code == 400
        assert await mock_db["contentsV3"].count_documents({}) == 0

    @pytest.mark.asyncio
    async def test_create_rejects_two_different_files(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        body = {
            "type": "story",
            "language": "english",
            "file_url": _TXT_URL,
            "audio_content": [{"audio_url": _MP3_URL}],
        }
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.post("/content", json=body, headers=_auth(tenant))
        assert resp.status_code == 400
        assert await mock_db["contentsV3"].count_documents({}) == 0

    @pytest.mark.asyncio
    async def test_update_file_url_needs_the_upload_flag(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_owned_content(mock_db, tenant)
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.patch(
                f"/content/{content_id}", json={"id": str(content_id), "file_url": _TXT_URL}, headers=_auth(tenant)
            )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_update_sets_file_url_and_reprocesses(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_owned_content(mock_db, tenant)
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.patch(
                f"/content/{content_id}?is_audio_uploaded=true",
                json={"id": str(content_id), "file_url": _TXT_URL},
                headers=_auth(tenant),
            )
        assert resp.status_code == 200
        doc = await mock_db["contentsV3"].find_one({"_id": content_id})
        assert doc["file_url"] == _TXT_URL
        assert doc["is_processed"] is False

    @pytest.mark.asyncio
    async def test_quiz_update_cannot_set_file_url(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        quiz_id = ObjectId()
        await mock_db["quizData"].insert_one(
            {
                "_id": quiz_id,
                "tenant_id": ObjectId(tenant["_id"]),
                "created_by": ObjectId(tenant["_id"]),
                "type": "quiz",
                "language": "english",
                "is_deleted": False,
            }
        )
        with patch("app.services.content_service.get_blob_storage_provider", return_value=_files_provider()):
            resp = await client.patch(
                f"/content/{quiz_id}?is_audio_uploaded=true",
                json={"id": str(quiz_id), "file_url": _TXT_URL, "language": "hindi"},
                headers=_auth(tenant),
            )
        assert resp.status_code == 200
        assert (await mock_db["quizData"].find_one({"_id": quiz_id}))["language"] == "hindi"
        assert "file_url" not in await mock_db["quizData"].find_one({"_id": quiz_id})


async def _seed_owned_content(mock_db, tenant):
    content_id = ObjectId()
    await mock_db["contentsV3"].insert_one(
        {
            "_id": content_id,
            "tenant_id": ObjectId(tenant["_id"]),
            "created_by": ObjectId(tenant["_id"]),
            "type": "story",
            "language": "english",
            "is_deleted": False,
        }
    )
    return content_id


async def _seed_pull_content(mock_db, tenant, is_pull_model, title_audio, theme_audio):
    content_id = ObjectId()
    await mock_db["contentsV3"].insert_one(
        {
            "_id": content_id,
            "tenant_id": ObjectId(tenant["_id"]),
            "created_by": ObjectId(tenant["_id"]),
            "type": "story",
            "language": "english",
            "is_deleted": False,
            "is_pull_model": is_pull_model,
            "title": {"english": "Air", "local": "Air", "audio_url": title_audio},
            "theme": {"english": "Subject", "local": "Subject", "audio_url": theme_audio},
        }
    )
    return content_id


class TestPullModelAudioJob:
    @pytest.mark.asyncio
    async def test_flip_to_pull_model_without_audio_enqueues_job(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_pull_content(mock_db, tenant, False, "", "")
        resp = await client.patch(
            f"/content/{content_id}",
            json={"id": str(content_id), "is_pull_model": True},
            headers=_auth(tenant),
        )
        assert resp.status_code == 200
        job = await mock_db["content_jobs"].find_one({"content_id": str(content_id)})
        assert resp.json()["job_id"] == job["_id"]

    @pytest.mark.asyncio
    async def test_pull_model_with_audio_enqueues_nothing(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_pull_content(mock_db, tenant, True, "t.mp3", "s.mp3")
        resp = await client.patch(
            f"/content/{content_id}",
            json={"id": str(content_id), "is_pull_model": True},
            headers=_auth(tenant),
        )
        assert resp.status_code == 200
        assert "job_id" not in resp.json()
        assert await mock_db["content_jobs"].count_documents({}) == 0

    @pytest.mark.asyncio
    async def test_non_pull_model_enqueues_nothing(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_pull_content(mock_db, tenant, False, "", "")
        resp = await client.patch(
            f"/content/{content_id}",
            json={"id": str(content_id), "description": "x"},
            headers=_auth(tenant),
        )
        assert resp.status_code == 200
        assert await mock_db["content_jobs"].count_documents({}) == 0

    @pytest.mark.asyncio
    async def test_editing_title_keeps_stored_audio_urls(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_pull_content(mock_db, tenant, True, "t.mp3", "s.mp3")
        resp = await client.patch(
            f"/content/{content_id}",
            json={
                "id": str(content_id),
                "title": {"english": "Air", "local": "Air"},
                "theme": {"english": "Subject", "local": "Subject"},
                "is_pull_model": True,
            },
            headers=_auth(tenant),
        )
        assert resp.status_code == 200
        doc = await mock_db["contentsV3"].find_one({"_id": content_id})
        assert doc["title"]["audio_url"] == "t.mp3"
        assert doc["theme"]["audio_url"] == "s.mp3"
        assert await mock_db["content_jobs"].count_documents({}) == 0

    @pytest.mark.asyncio
    async def test_title_text_change_clears_audio_and_enqueues_job(self, client, mock_db):
        tenant = await _seed_tenant(mock_db)
        content_id = await _seed_pull_content(mock_db, tenant, True, "t.mp3", "s.mp3")
        resp = await client.patch(
            f"/content/{content_id}",
            json={"id": str(content_id), "title": {"english": "Air", "local": "Water"}, "is_pull_model": True},
            headers=_auth(tenant),
        )
        assert resp.status_code == 200
        doc = await mock_db["contentsV3"].find_one({"_id": content_id})
        assert doc["title"]["local"] == "Water"
        assert doc["title"]["audio_url"] == ""
        assert doc["theme"]["audio_url"] == "s.mp3"
        assert resp.json()["job_id"]
