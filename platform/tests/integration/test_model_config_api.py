from __future__ import annotations

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.platform.auth.dependencies import get_db
from app.platform.auth.jwt import create_access_token
from app.repositories.model_config_repository import ModelConfigRepository
from tests.support.mongomock_async import AsyncMongoMockClient

URL = "/textbook-remediation/model-configs"
KEY = "sk-" + "q" * 20 + "abcd"
BODY = {"language": "kn", "subject": "Science", "tasks": {"ocr": {"engine": "mistral", "model": "m", "api_key": KEY}}}


@pytest_asyncio.fixture
async def client(monkeypatch):
    monkeypatch.setenv("BYOK_ENCRYPTION_KEY", Fernet.generate_key().decode())
    db = AsyncMongoMockClient()["seeds_test_model_config"]

    await ModelConfigRepository.ensure_indexes(db)

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def _headers(tenant_id: str, role: str = "tenant") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token({'sub': 'u', 'role': role, 'tenant_id': tenant_id})}"}


async def test_crud_masks_key_and_normalizes_subject(client):
    created = await client.post(URL, json=BODY, headers=_headers("a"))
    assert created.status_code == 201
    assert created.json()["subject"] == "science"
    assert created.json()["tasks"]["ocr"]["api_key_masked"] == "****abcd"
    listed = await client.get(URL, headers=_headers("a"))
    assert KEY not in listed.text
    config_id = created.json()["config_id"]
    updated = await client.put(f"{URL}/{config_id}", json={"tasks": {"ocr": {"model": "m2"}}}, headers=_headers("a"))
    assert updated.json()["tasks"]["ocr"]["model"] == "m2"
    assert updated.json()["tasks"]["ocr"]["api_key_masked"] == "****abcd"
    assert (await client.delete(f"{URL}/{config_id}", headers=_headers("a"))).status_code == 204


async def test_duplicate_scope_conflicts(client):
    await client.post(URL, json=BODY, headers=_headers("a"))
    assert (await client.post(URL, json=BODY, headers=_headers("a"))).status_code == 409


async def test_other_tenant_cannot_see_or_change_entry(client):
    config_id = (await client.post(URL, json=BODY, headers=_headers("a"))).json()["config_id"]
    assert (await client.get(URL, headers=_headers("b"))).json()["items"] == []
    assert (await client.put(f"{URL}/{config_id}", json={"tasks": {"ocr": {"model": "m"}}}, headers=_headers("b"))).status_code == 404
    assert (await client.delete(f"{URL}/{config_id}", headers=_headers("b"))).status_code == 404


@pytest.mark.parametrize("method", ["post", "put", "delete"])
async def test_write_routes_deny_other_roles(client, method):
    created = await client.post(URL, json=BODY, headers=_headers("a"))
    url = URL if method == "post" else f"{URL}/{created.json()['config_id']}"
    kwargs = {"json": BODY} if method != "delete" else {}
    assert (await getattr(client, method)(url, headers=_headers("a", "teacher"), **kwargs)).status_code == 403


async def test_validation_error_does_not_echo_the_api_key(client, caplog):
    key = "sk-leakcheck-" + "z" * 600
    body = {"tasks": {"ocr": {"api_key": key}}}
    with caplog.at_level("WARNING"):
        response = await client.post(URL, json=body, headers=_headers("a"))
    assert response.status_code == 422
    assert key not in response.text
    assert key not in caplog.text


@pytest.mark.parametrize(("role", "status"), [("teacher", 403), ("student", 403), ("content_creator", 200)])
async def test_role_check(client, role, status):
    assert (await client.get(URL, headers=_headers("a", role))).status_code == status
    assert (await client.get(URL)).status_code in (401, 403)
