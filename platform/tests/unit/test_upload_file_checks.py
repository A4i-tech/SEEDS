from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from app.consumers import content_job_consumer as consumer
from app.providers import blob_storage
from app.providers.blob_storage import INPUT_CONTAINER, OUTPUT_CONTAINER, BlobStorageProvider
from app.repositories.content_job_repository import ContentJobRepository
from app.repositories.content_repository import ContentRepository
from tests.support.mongomock_async import AsyncMongoMockClient

HOST = "https://acct.blob.core.windows.net"
LIMIT = 100


@pytest.fixture
def provider(monkeypatch):
    settings = SimpleNamespace(
        max_upload_file_bytes=LIMIT,
        storage_backend="azure",
        azure_storage_connection_string="",
        azure_storage_account_name="acct",
        accountkey="",
        azure_storage_account_key="k",
    )
    monkeypatch.setattr(blob_storage, "get_settings", lambda: settings)
    p = BlobStorageProvider()
    p.blob_size = AsyncMock(return_value=1)
    return p


@pytest.mark.parametrize(
    "url",
    [
        f"{HOST}/input-container/a.txt",
        f"{HOST}/input-container/folder/a.mp3",
        "https://other.example.com/input-container/a.txt",
    ],
)
def test_own_blob_accepts_our_input_files(provider, url):
    container, path = provider.own_blob(url, INPUT_CONTAINER)
    assert container == INPUT_CONTAINER
    assert path in url


@pytest.mark.parametrize(
    "url",
    [
        f"{HOST}/other-container/a.txt",
        f"{HOST}/input-container/../secret/a.txt",
        f"{HOST}/input-container/a.txt?sig=x",
        f"{HOST}/input-container",
    ],
)
def test_own_blob_rejects_foreign_or_odd_urls(provider, url):
    with pytest.raises(ValueError):
        provider.own_blob(url, INPUT_CONTAINER)


async def test_check_upload_accepts_small_mp3_and_txt(provider):
    await provider.check_upload(f"{HOST}/input-container/a.txt")
    await provider.check_upload(f"{HOST}/input-container/a.mp3")


async def test_check_upload_rejects_other_extensions(provider):
    with pytest.raises(ValueError, match="Only .mp3 and .txt"):
        await provider.check_upload(f"{HOST}/input-container/a.pdf")


async def test_check_upload_rejects_files_over_the_limit(provider):
    provider.blob_size = AsyncMock(return_value=LIMIT + 1)
    with pytest.raises(ValueError, match="smaller"):
        await provider.check_upload(f"{HOST}/input-container/a.txt")
    provider.blob_size = AsyncMock(return_value=LIMIT)
    await provider.check_upload(f"{HOST}/input-container/a.txt")


async def _run_job(blob, content_doc):
    db = AsyncMongoMockClient()["seeds"]
    content_id = ObjectId()
    tenant_id = ObjectId()
    await db["contentsV3"].insert_one({"_id": content_id, "tenant_id": tenant_id, "is_pull_model": False, **content_doc})
    job = await db["content_jobs"].insert_one(
        {"status": "pending", "content_id": str(content_id), "tenant_id": tenant_id, "staged": False}
    )
    job_doc = await db["content_jobs"].find_one({"_id": job.inserted_id})
    await consumer._process_audio_content_job(
        job_doc,
        ContentJobRepository(db),
        ContentRepository(db),
        blob,
    )
    return await db["contentsV3"].find_one({"_id": content_id}), str(tenant_id), str(content_id)


async def test_job_copies_text_file_to_a_tenant_path():
    uploaded = {}

    async def upload(container, name, data, content_type):
        uploaded.update(container=container, name=name, body=data, content_type=content_type)
        return f"{HOST}/{container}/{name}"

    blob = MagicMock(check_upload=AsyncMock(), download_from_url=AsyncMock(return_value=b"hello"), upload_file=upload)

    doc, tenant_id, content_id = await _run_job(blob, {"file_url": f"{HOST}/input-container/book.txt"})

    assert uploaded["container"] == OUTPUT_CONTAINER
    assert uploaded["name"] == f"{tenant_id}/{content_id}/book.txt"
    assert uploaded["body"] == b"hello"
    assert doc["file_url"] == f"{HOST}/output-container/{tenant_id}/{content_id}/book.txt"
    assert doc["is_processed"] is True
    blob.check_upload.assert_awaited_once_with(f"{HOST}/input-container/book.txt")


async def test_job_does_not_copy_a_text_file_twice():
    url = f"{HOST}/output-container/t/c/book.txt"
    blob = MagicMock(check_upload=AsyncMock(), upload_file=AsyncMock())

    doc, _, _ = await _run_job(blob, {"file_url": url})

    assert doc["file_url"] == url
    blob.upload_file.assert_not_awaited()


async def test_job_points_file_url_at_the_processed_audio():
    wav = f"{HOST}/output-container/story.wav"
    mp3 = f"{HOST}/input-container/story.mp3"
    with patch.object(consumer, "_process_audio_item", AsyncMock(return_value=(wav, 3.0))):
        doc, _, _ = await _run_job(MagicMock(), {"file_url": mp3, "audio_content": [{"audio_url": mp3}]})

    assert doc["file_url"] == wav
    assert doc["audio_content"][0]["audio_url"] == wav
    assert doc["audio_content"][0]["duration_seconds"] == 3.0


async def test_job_dead_letters_a_text_file_the_check_refuses():
    blob = MagicMock(check_upload=AsyncMock(side_effect=ValueError("not ours")))

    with pytest.raises(ValueError, match="not ours"):
        await _run_job(blob, {"file_url": f"{HOST}/input-container/book.txt"})
