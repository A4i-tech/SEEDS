from __future__ import annotations

import asyncio

import httpx
import pytest
from bson import ObjectId
from fastapi import FastAPI

from app.controllers import internal_remediation_controller, textbook_remediation_controller
from app.models.remediation_job import ArtifactName, CatalogChapter
from app.platform.auth.dependencies import get_current_user, get_db
from app.platform.error_handling import register_error_handlers
from app.providers.blob_storage import get_blob_storage_provider
from app.repositories.textbook_remediation_repository import TextbookRemediationRepository
from tests.support.mongomock_async import AsyncMongoMockClient

EXPORT = {"Authorization": "Bearer export-secret"}


class _Blob:
    async def download_from_url(self, url: str) -> bytes:
        return b"from  remediated\n\nsame"


def _catalog(**changes) -> dict[str, object]:
    return {
        "board_code": "KSEEB", "board_name": "Karnataka", "state": "Karnataka", "class": 5, "subject": "Science",
        "medium": "Kannada", "book_title": "Science 5", "edition": "2024", "number": 3, "title": "Plants",
        **changes,
    }


@pytest.fixture
def db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture
def user():
    return {"sub": "admin-1", "tenant_id": "tenant-a", "role": "tenant"}


@pytest.fixture
async def client(db, user, monkeypatch):
    monkeypatch.setenv("PEDAGOGY_EXPORT_TOKEN", "export-secret")
    monkeypatch.setenv("PEDAGOGY_URL", "")
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(textbook_remediation_controller.router)
    app.include_router(internal_remediation_controller.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_blob_storage_provider] = _Blob
    app.dependency_overrides[get_current_user] = lambda: user
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def _job(db, tenant_id="tenant-a") -> str:
    repo = TextbookRemediationRepository(db)
    job = await repo.create(
        job_id=ObjectId(), tenant_id=tenant_id, source_name="ch3.pdf", source_url="u", language="kn"
    )
    await repo.record_artifacts(job.job_id, {ArtifactName.REMEDIATED: "https://blob/r.md"}, {})
    return job.job_id


async def _mapped_verified(client, db, **kwargs) -> str:
    job_id = await _job(db, **kwargs)
    await TextbookRemediationRepository(db).set_catalog(job_id, CatalogChapter(**_catalog()), keep_choice=False)
    assert (await client.post(f"/textbook-remediation/jobs/{job_id}/verify", json={"title": ""})).status_code == 200
    return job_id


async def _ingest(client) -> dict[str, bool]:
    body = (await client.get("/internal/remediation/chapters", headers=EXPORT)).json()
    return {item["job_id"]: item["ingest"] for item in body["items"]}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
async def test_export_refuses_a_bad_token(client, headers):
    for path in ("/internal/remediation/chapters", f"/internal/remediation/chapters/{ObjectId()}"):
        assert (await client.get(path, headers=headers)).status_code == 401


async def test_export_refuses_every_call_when_the_token_is_not_set(client, monkeypatch):
    monkeypatch.setenv("PEDAGOGY_EXPORT_TOKEN", "")
    from app.platform.settings import get_settings

    get_settings.cache_clear()
    assert (await client.get("/internal/remediation/chapters", headers=EXPORT)).status_code == 401


async def test_the_first_verified_job_stays_chosen_until_an_admin_picks_another(client, db):
    first = await _mapped_verified(client, db)
    second = await _mapped_verified(client, db)
    assert await _ingest(client) == {first: True, second: False}

    await asyncio.sleep(0.05)
    assert (await client.post(f"/textbook-remediation/jobs/{second}/catalog/choose")).status_code == 200
    assert await _ingest(client) == {first: False, second: True}

    await TextbookRemediationRepository(db).soft_delete("tenant-a", second)
    body = (await client.get("/internal/remediation/chapters", headers=EXPORT)).json()
    assert body["deleted"] == [second]
    assert await _ingest(client) == {first: True}


async def test_mapping_a_verified_job_chooses_it_and_a_new_key_moves_the_choice(client, db):
    job_id = await _job(db)
    await client.post(f"/textbook-remediation/jobs/{job_id}/verify", json={"title": ""})
    url = f"/textbook-remediation/jobs/{job_id}/catalog"

    first = (await client.put(url, json=_catalog())).json()
    assert first["catalog"]["class"] == 5
    assert first["catalog_chosen_at"]

    await asyncio.sleep(0.05)
    same_key = (await client.put(url, json=_catalog(subject="SCIENCE", title="Renamed"))).json()
    assert same_key["catalog_chosen_at"] == first["catalog_chosen_at"]

    new_key = (await client.put(url, json=_catalog(number=4))).json()
    assert new_key["catalog_chosen_at"] > first["catalog_chosen_at"]


async def test_each_tenant_has_its_own_chosen_job(client, db, user):
    a = await _mapped_verified(client, db)
    user["tenant_id"] = "tenant-b"
    b = await _mapped_verified(client, db, tenant_id="tenant-b")
    assert await _ingest(client) == {a: True, b: True}


async def test_public_routes_hide_another_tenants_job(client, db, user):
    theirs = await _mapped_verified(client, db)
    user["tenant_id"] = "tenant-b"
    mine = await _mapped_verified(client, db, tenant_id="tenant-b")
    base = "/textbook-remediation/jobs"

    assert (await client.put(f"{base}/{theirs}/catalog", json=_catalog())).status_code == 404
    assert (await client.post(f"{base}/{theirs}/catalog/choose")).status_code == 404
    assert (await client.get(f"{base}/{theirs}/alternatives")).status_code == 404
    assert (await client.get(f"{base}/{mine}/compare", params={"other": theirs})).status_code == 404
    items = (await client.get(f"{base}/{mine}/alternatives")).json()["items"]
    assert [(i["job_id"], i["chosen"]) for i in items] == [(mine, True)]


async def test_a_volunteer_cannot_map_or_choose(client, db, user):
    job_id = await _mapped_verified(client, db)
    user["role"] = "textbook_remediation_volunteer"
    base = f"/textbook-remediation/jobs/{job_id}"

    assert (await client.put(f"{base}/catalog", json=_catalog())).status_code == 403
    assert (await client.post(f"{base}/catalog/choose")).status_code == 403
    assert (await client.get(f"{base}/alternatives")).status_code == 403
    assert (await client.get(f"{base}/compare", params={"other": job_id})).status_code == 403
    assert (await client.get("/textbook-remediation/catalog/boards")).status_code == 403


async def test_export_gives_the_text_of_the_chosen_verified_job_only(client, db):
    first = await _mapped_verified(client, db)
    second = await _mapped_verified(client, db)
    unmapped = await _job(db)
    url = "/internal/remediation/chapters"

    body = (await client.get(f"{url}/{first}", headers=EXPORT)).json()
    assert (body["text"], body["verified_by"], body["catalog"]["class"]) == ("from  remediated\n\nsame", "admin-1", 5)
    assert (await client.get(f"{url}/{second}", headers=EXPORT)).status_code == 409
    assert (await client.get(f"{url}/{unmapped}", headers=EXPORT)).status_code == 404
    assert (await client.get(f"{url}/{ObjectId()}", headers=EXPORT)).status_code == 404

    await TextbookRemediationRepository(db).update_draft(first, "edited")
    assert (await client.get(f"{url}/{first}", headers=EXPORT)).status_code == 409

    await TextbookRemediationRepository(db).soft_delete("tenant-a", first)
    assert (await client.get(f"{url}/{first}", headers=EXPORT)).status_code == 404


async def test_compare_ignores_spacing_and_returns_the_original_blocks(client, db):
    left = await _mapped_verified(client, db)
    right = await _mapped_verified(client, db)
    await TextbookRemediationRepository(db).update_draft(right, "from remediated\n\nnew\n\nsame")

    response = await client.get(f"/textbook-remediation/jobs/{left}/compare", params={"other": right})
    assert response.json()["blocks"] == [
        {"op": "equal", "left": ["from  remediated"], "right": ["from remediated"]},
        {"op": "insert", "left": [], "right": ["new"]},
        {"op": "equal", "left": ["same"], "right": ["same"]},
    ]


async def test_catalog_says_upload_still_works_when_pedagogy_is_not_set(client):
    response = await client.get("/textbook-remediation/catalog/books", params={"board": "KSEEB"})
    assert response.status_code == 503
    assert "set the chapter later" in response.json()["message"]
