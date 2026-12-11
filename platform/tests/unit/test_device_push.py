from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.controllers.device_push_controller import router
from app.models.device_integration import DeviceIntegration
from app.models.device_push import (
    DevicePushRecord,
    VembiPushReply,
    VembiPushRequest,
)
from app.models.requests.device_push_requests import DevicePushCallback, DevicePushRequest
from app.platform.auth.dependencies import get_current_user, get_db
from app.platform.error_handling import (
    ConfigurationError,
    UnauthorizedError,
    register_error_handlers,
)
from app.providers import vembi_client as providers
from app.providers.vembi_client import VembiClient, get_push_client
from app.repositories.device_push_repository import DevicePushRepository
from app.services.device_push_service import DevicePushService
from tests.support.mongomock_async import AsyncMongoMockClient

TENANT = "69660fae7fccd4ee129e58ae"
OTHER_TENANT = "69660fae7fccd4ee129e58af"
WAV = "https://acct.blob.core.windows.net/output-container/a.wav"
TXT = "https://acct.blob.core.windows.net/output-container/t/c/a.txt"
SAS = WAV + "?sig=secret-token"


@pytest.fixture
def db():
    return AsyncMongoMockClient()["test_seeds"]


def _integration(device_type, **overrides):
    doc = {
        "device_type": device_type,
        "provider": "vembi",
        "base_url": "https://vembi.test",
        "api_key": "key",
        "accepted_file": "text" if device_type == "hexis" else "audio",
        "timeout_seconds": 10,
        "enabled": True,
        "callback_header": "x-test-signature",
        "callback_secret": "test-callback-secret",
    }
    doc.update(overrides)
    return doc


@pytest.fixture
async def integrations(db):
    await db["deviceIntegrations"].insert_many([_integration("iris"), _integration("hexis")])


@pytest.fixture
def blob(monkeypatch):
    def own_blob(url, container):
        if f"/{container}/" not in url:
            raise ValueError(f"File must be in the {container} container of the platform storage account.")

    provider = SimpleNamespace(get_sas_url_from_blob_url=AsyncMock(return_value=SAS), own_blob=own_blob)
    monkeypatch.setattr("app.services.device_push_service.get_blob_storage_provider", lambda: provider)
    return provider


def _vembi(handler) -> VembiClient:
    return VembiClient(httpx.AsyncClient(base_url="https://vembi.test", transport=httpx.MockTransport(handler)))


@pytest.fixture
def vembi_calls():
    calls = type("Calls", (list,), {})()

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"sourceId": "src-1", "status": "PROCESSING"})
        return httpx.Response(
            200, json={"sourceId": "src-1", "status": "SUCCESS", "lastSyncedAt": "2026-11-12T11:29:14+05:30"}
        )

    calls.client = _vembi(handler)
    return calls


async def _content(db, **overrides):
    doc = {
        "_id": ObjectId(),
        "tenant_id": ObjectId(TENANT),
        "type": "story",
        "language": "kn",
        "title": {"english": "Mina Quest", "local": "", "audio_url": ""},
        "file_url": WAV,
        "is_processed": True,
        "is_deleted": False,
    }
    doc.update(overrides)
    await db["contentsV3"].insert_one(doc)
    return str(doc["_id"])


@pytest.fixture
def user():
    return {"tenant_id": TENANT, "role": "school_admin"}


@pytest.fixture
async def client(db, user, integrations, blob, vembi_calls, monkeypatch):
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr("app.services.device_push_service.get_push_client", lambda integration: vembi_calls.client)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _push(client, content_id, device_type="iris", device_id="2000", key="key-1"):
    return await client.post(
        "/devices/push",
        json={"content_id": content_id, "device_id": device_id, "device_type": device_type},
        headers={"Idempotency-Key": key},
    )


def _push_request() -> VembiPushRequest:
    return VembiPushRequest(
        device_id="2000", device_type="iris", file_url=SAS, language="kn", title="T"
    )


def test_request_models_validate():
    DevicePushRequest(content_id="a" * 24, device_id="1", device_type="iris")
    with pytest.raises(ValueError):
        DevicePushRequest(content_id="a" * 24, device_id="1", device_type="")
    with pytest.raises(ValueError):
        DevicePushRequest(device_id="1", device_type="iris")
    with pytest.raises(ValueError):
        DevicePushCallback(source_id="s", status="SYNCED")


async def test_vembi_client_push():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"sourceId": "s1", "status": "PROCESSING"})

    client = _vembi(handler)
    reply = await client.push(_push_request(), "key-1")

    assert reply.source_id == "s1"
    assert seen[0].headers["idempotency-key"] == "key-1"
    assert json.loads(seen[0].content) == {
        "deviceId": "2000",
        "deviceType": "iris",
        "fileUrl": SAS,
        "language": "kn",
        "title": "T",
    }


async def test_vembi_client_errors():
    failing = _vembi(lambda r: httpx.Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        await failing.push(_push_request(), "key-1")


async def test_repository_roundtrip(db):
    repo = DevicePushRepository(db)
    await DevicePushRepository.ensure_indexes(db)
    record = DevicePushRecord(
        source_id="s1",
        tenant_id=TENANT,
        content_id="c",
        device_id="1",
        device_type="iris",
        status="PROCESSING",
        queued_at=datetime.now(UTC),
    )
    stored = await repo.insert_if_absent(record)

    assert stored.source_id == "s1"
    assert await repo.find_by_source_id_and_tenant("s1", TENANT)
    assert await repo.find_by_source_id_and_tenant("s1", OTHER_TENANT) is None
    updated = await repo.update_status("s1", "SUCCESS", datetime(2099, 1, 1, tzinfo=UTC))
    assert updated.status == "SUCCESS"
    again = await repo.update_status("s1", "PROCESSING", datetime(2100, 1, 1, tzinfo=UTC))
    assert again.status == "SUCCESS"
    assert again.synced_at == updated.synced_at
    assert await repo.update_status("nope", "SUCCESS", datetime(2099, 1, 1, tzinfo=UTC)) is None
    again_stored = await repo.insert_if_absent(record)
    assert again_stored.status == "SUCCESS"
    assert await db["devicePushes"].count_documents({"source_id": "s1"}) == 1


async def test_iris_push_sends_sas_url_and_stores_record(client, db, vembi_calls, blob):
    content_id = await _content(db)

    response = await _push(client, content_id)

    assert response.status_code == 200
    assert response.json() == {"source_id": "src-1", "status": "PROCESSING"}
    blob.get_sas_url_from_blob_url.assert_awaited_once_with(WAV, expiry_hours=1)
    sent = json.loads(vembi_calls[0].content)
    assert sent["fileUrl"] == SAS
    assert sent["language"] == "kn"
    assert sent["title"] == "Mina Quest"
    assert "folder" not in sent
    record = await db["devicePushes"].find_one({"source_id": "src-1"})
    assert record["tenant_id"] == TENANT
    assert record["device_type"] == "iris"
    assert record["status"] == "PROCESSING"


async def test_hexis_push_sends_text_file(client, db, blob):
    content_id = await _content(db, file_url=TXT)

    response = await _push(client, content_id, device_type="hexis")

    assert response.status_code == 200
    blob.get_sas_url_from_blob_url.assert_awaited_once_with(TXT, expiry_hours=1)


@pytest.mark.parametrize("file_url", ["", "https://acct.blob.core.windows.net/input-container/a.mp3"])
async def test_content_without_own_output_file_is_rejected(client, db, vembi_calls, blob, file_url):
    content_id = await _content(db, file_url=file_url)

    response = await _push(client, content_id)

    assert response.status_code == 422
    assert vembi_calls == []
    blob.get_sas_url_from_blob_url.assert_not_awaited()


async def test_unprocessed_content_returns_409(client, db, vembi_calls):
    content_id = await _content(db, is_processed=False)

    response = await _push(client, content_id)

    assert response.status_code == 409
    assert response.json()["code"] == "CONTENT_NOT_PROCESSED"
    assert vembi_calls == []


async def test_other_tenant_content_returns_404(client, db, vembi_calls):
    content_id = await _content(db, tenant_id=ObjectId(OTHER_TENANT))

    response = await _push(client, content_id)

    assert response.status_code == 404
    assert vembi_calls == []


async def test_same_source_id_for_two_tenants_keeps_two_records(db):
    repo = DevicePushRepository(db)
    await DevicePushRepository.ensure_indexes(db)
    for tenant in (TENANT, OTHER_TENANT):
        await repo.insert_if_absent(
            DevicePushRecord(
                source_id="s1",
                tenant_id=tenant,
                content_id="c",
                device_id="1",
                device_type="iris",
                status="PROCESSING",
                queued_at=datetime.now(UTC),
            )
        )

    assert await db["devicePushes"].count_documents({"source_id": "s1"}) == 2
    assert (await repo.find_by_source_id_and_tenant("s1", OTHER_TENANT)).tenant_id == OTHER_TENANT


async def test_idempotency_key_is_sent_to_vembi(client, db, vembi_calls):
    content_id = await _content(db)

    await _push(client, content_id, key="abc-123")

    assert vembi_calls[0].headers["idempotency-key"] == f"{TENANT}:abc-123"


async def test_repeated_key_keeps_one_record_and_its_state(client, db, vembi_calls):
    content_id = await _content(db)
    first = await _push(client, content_id, key="same")
    await db["devicePushes"].update_one({"source_id": "src-1"}, {"$set": {"status": "FAILED"}})

    second = await _push(client, content_id, key="same")

    assert first.json()["source_id"] == second.json()["source_id"] == "src-1"
    assert second.json()["status"] == "FAILED"
    assert await db["devicePushes"].count_documents({}) == 1


async def test_content_already_pushed_successfully_is_not_pushed_again(client, db, vembi_calls):
    content_id = await _content(db)
    await _push(client, content_id)
    await db["devicePushes"].update_one({"source_id": "src-1"}, {"$set": {"status": "SUCCESS"}})

    response = await _push(client, content_id, key="key-2")

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"
    assert len(vembi_calls) == 1


async def test_content_pushed_successfully_to_one_device_can_go_to_another(client, db, vembi_calls):
    content_id = await _content(db)
    await _push(client, content_id)
    await db["devicePushes"].update_one({"source_id": "src-1"}, {"$set": {"status": "SUCCESS"}})

    response = await _push(client, content_id, device_id="3000", key="key-2")

    assert response.status_code == 200
    assert len(vembi_calls) == 2


async def test_push_without_idempotency_key_is_rejected(client, db, vembi_calls):
    content_id = await _content(db)

    response = await client.post(
        "/devices/push", json={"content_id": content_id, "device_id": "2000", "device_type": "iris"}
    )

    assert response.status_code == 422
    assert vembi_calls == []


async def test_no_sas_token_in_logs(client, db, caplog):
    content_id = await _content(db)
    caplog.set_level("DEBUG")

    await _push(client, content_id)

    assert "secret-token" not in caplog.text


@pytest.mark.parametrize("role", ["teacher", "student"])
async def test_disallowed_role_is_refused(client, db, user, role):
    user["role"] = role
    content_id = await _content(db)

    assert (await _push(client, content_id)).status_code == 403
    assert (await client.get("/devices/push/any/status")).status_code == 403


@pytest.mark.parametrize("role", ["school_admin", "tenant", "content_creator"])
async def test_allowed_roles_can_push(client, db, user, role):
    user["role"] = role

    assert (await _push(client, await _content(db))).status_code == 200


async def test_status_reads_processing_without_polling_vembi(client, db, vembi_calls):
    await _push(client, await _content(db))

    response = await client.get("/devices/push/src-1/status")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PROCESSING"
    assert body["devices"][0]["device_id"] == "2000"
    assert body["devices"][0]["device_type"] == "iris"
    assert len(vembi_calls) == 1
    await client.get("/devices/push/src-1/status")
    assert len(vembi_calls) == 1


@pytest.mark.parametrize("final", ["SUCCESS", "FAILED"])
async def test_final_status_does_not_call_vembi(client, db, vembi_calls, final):
    await db["devicePushes"].insert_one(
        {
            "source_id": "done",
            "tenant_id": TENANT,
            "content_id": "c",
            "device_id": "1",
            "device_type": "hexis",
            "status": final,
            "queued_at": datetime(2026, 1, 1, tzinfo=UTC),
            "synced_at": datetime(2026, 1, 1, tzinfo=UTC),
        }
    )

    response = await client.get("/devices/push/done/status")

    assert response.json()["status"] == final
    assert vembi_calls == []


async def test_status_of_other_tenant_or_unknown_is_404(client, db):
    await _queued(db, "x")
    await db["devicePushes"].update_one({"source_id": "x"}, {"$set": {"tenant_id": OTHER_TENANT}})

    assert (await client.get("/devices/push/x/status")).status_code == 404
    assert (await client.get("/devices/push/none/status")).status_code == 404


async def _queued(db, source_id="src-9"):
    await db["devicePushes"].insert_one(
        {
            "source_id": source_id,
            "tenant_id": TENANT,
            "content_id": "c",
            "device_id": "1",
            "device_type": "iris",
            "status": "PROCESSING",
            "queued_at": datetime(2026, 1, 1, tzinfo=UTC),
            "synced_at": None,
        }
    )


async def _callback(client, payload, secret="test-callback-secret", sign=True):
    raw = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if sign:
        headers["x-test-signature"] = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return await client.post("/devices/push/callback", content=raw, headers=headers)


@pytest.mark.parametrize("status", ["PROCESSING", "SUCCESS", "FAILED"])
async def test_callback_updates_status_without_token(client, db, status):
    await _queued(db)

    response = await _callback(client, {"source_id": "src-9", "status": status, "synced_at": "2026-11-12T10:00:00+00:00"})

    assert response.status_code == 200
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == status


async def test_callback_bad_status_and_unknown_source(client, db):
    await _queued(db)

    assert (await _callback(client, {"source_id": "src-9", "status": "SYNCED"})).status_code == 422
    assert (await _callback(client, {"source_id": "nope", "status": "SUCCESS", "synced_at": "2026-11-12T10:00:00+00:00"})).status_code == 404
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == "PROCESSING"


async def test_callback_without_signature_is_401(client, db):
    await _queued(db)
    payload = {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T10:00:00+00:00"}

    assert (await _callback(client, payload, sign=False)).status_code == 401
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == "PROCESSING"


async def test_callback_with_wrong_signature_is_401(client, db):
    await _queued(db)
    payload = {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T10:00:00+00:00"}

    assert (await _callback(client, payload, secret="wrong-secret")).status_code == 401
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == "PROCESSING"


async def test_callback_with_non_ascii_signature_is_401(db, integrations):
    await _queued(db)
    raw = json.dumps(
        {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T10:00:00+00:00"}
    ).encode()

    with pytest.raises(UnauthorizedError):
        await DevicePushService(db).apply_callback(raw, {"x-test-signature": "sha256=é"})

    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == "PROCESSING"


async def test_repeat_callback_is_safe(client, db):
    await _queued(db)
    payload = {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T11:29:14+05:30"}

    first = await _callback(client, payload)
    second = await _callback(client, payload)

    assert first.status_code == second.status_code == 200
    assert await db["devicePushes"].count_documents({"source_id": "src-9"}) == 1


async def test_stale_callback_is_ignored(client, db):
    await _queued(db)

    await _callback(client, {"source_id": "src-9", "status": "PROCESSING", "synced_at": "2026-11-12T10:00:00+00:00"})
    stale = await _callback(
        client, {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T09:00:00+00:00"}
    )

    assert stale.status_code == 200
    assert stale.json()["status"] == "PROCESSING"


@pytest.mark.parametrize("final", ["SUCCESS", "FAILED"])
async def test_final_status_never_regresses(client, db, final):
    await _queued(db)

    await _callback(client, {"source_id": "src-9", "status": final, "synced_at": "2026-11-12T10:00:00+00:00"})
    later = await _callback(
        client, {"source_id": "src-9", "status": "PROCESSING", "synced_at": "2026-11-13T10:00:00+00:00"}
    )

    assert later.status_code == 200
    assert later.json()["status"] == final
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == final


async def test_callback_for_source_in_two_tenants_updates_nothing(client, db):
    await _queued(db)
    await db["devicePushes"].insert_one(
        {**await db["devicePushes"].find_one({"source_id": "src-9"}, {"_id": 0}), "tenant_id": OTHER_TENANT}
    )

    response = await _callback(
        client, {"source_id": "src-9", "status": "SUCCESS", "synced_at": "2026-11-12T10:00:00+00:00"}
    )

    assert response.status_code == 404
    assert await db["devicePushes"].count_documents({"status": "PROCESSING"}) == 2


async def test_push_client_is_built_from_the_integration_and_shared():
    integration = DeviceIntegration.model_validate(_integration("iris", base_url="https://other.test", api_key="k2"))

    first = get_push_client(integration)

    assert get_push_client(integration) is first
    assert str(first._client.base_url) == "https://other.test"
    assert first._client.headers["Authorization"] == "Bearer k2"
    await first.close()
    providers._clients.clear()


def test_unknown_provider_fails_loudly():
    integration = DeviceIntegration.model_validate(_integration("iris", provider="nope"))

    with pytest.raises(ConfigurationError):
        get_push_client(integration)


async def test_unknown_device_type_is_rejected(client, db, vembi_calls):
    content_id = await _content(db)

    response = await _push(client, content_id, device_type="braille-x")

    assert response.status_code == 422
    assert vembi_calls == []


async def test_device_types_list_shows_enabled_types_without_secrets(client, db):
    await db["deviceIntegrations"].insert_one(_integration("braille-x", enabled=False))

    response = await client.get("/devices/push/integrations")

    assert response.status_code == 200
    assert response.json() == [
        {"device_type": "hexis", "provider": "vembi", "accepted_file": "text"},
        {"device_type": "iris", "provider": "vembi", "accepted_file": "audio"},
    ]


@pytest.mark.parametrize(("device_type", "file_url"), [("hexis", WAV), ("iris", TXT)])
async def test_device_refuses_a_file_it_does_not_take(client, db, vembi_calls, device_type, file_url):
    content_id = await _content(db, file_url=file_url)

    response = await _push(client, content_id, device_type=device_type)

    assert response.status_code == 422
    assert vembi_calls == []


async def test_disabled_integration_is_rejected(client, db, vembi_calls):
    await db["deviceIntegrations"].update_one({"device_type": "iris"}, {"$set": {"enabled": False}})
    content_id = await _content(db)

    response = await _push(client, content_id, device_type="iris")

    assert response.status_code == 422
    assert vembi_calls == []


async def test_another_provider_is_used_from_its_own_record(client, db, vembi_calls, monkeypatch):
    stub = SimpleNamespace(push=AsyncMock(return_value=VembiPushReply(source_id="acme-1")))
    seen = []
    monkeypatch.setattr(
        "app.services.device_push_service.get_push_client",
        lambda integration: seen.append(integration.provider) or stub,
    )
    await db["deviceIntegrations"].insert_one(
        _integration("acme-reader", provider="acme")
    )
    content_id = await _content(db)

    pushed = await _push(client, content_id, device_type="acme-reader")

    assert pushed.status_code == 200
    assert seen == ["acme"]


def test_vembi_models_accept_camel_case_and_snake_case():
    assert VembiPushReply.model_validate({"sourceId": "s1"}).source_id == "s1"
    assert VembiPushReply.model_validate({"source_id": "s1"}).source_id == "s1"
    callback = DevicePushCallback.model_validate_json(
        '{"sourceId": "s1", "status": "FAILED", "syncedAt": "2026-11-12T11:29:14+05:30"}'
    )
    assert callback.source_id == "s1"
    with pytest.raises(ValueError):
        DevicePushCallback.model_validate_json('{"source_id": "s1", "status": "PROCESSING"}')


async def test_vembi_outage_raises_for_server_500(client, db, vembi_calls):
    content_id = await _content(db)

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout")

    vembi_calls.client = _vembi(down)

    with pytest.raises(httpx.ConnectTimeout):
        await _push(client, content_id)

    assert await db["devicePushes"].count_documents({}) == 0


async def test_callback_accepts_camel_case_body(client, db):
    await _queued(db)

    response = await _callback(
        client, {"sourceId": "src-9", "status": "SUCCESS", "syncedAt": "2026-11-12T11:29:14+05:30"}
    )

    assert response.status_code == 200
    assert (await db["devicePushes"].find_one({"source_id": "src-9"}))["status"] == "SUCCESS"
