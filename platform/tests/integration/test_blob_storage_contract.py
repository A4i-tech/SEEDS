from __future__ import annotations

import os
import uuid

import httpx
import pytest

from app.platform.settings import get_settings
from app.providers import blob_storage
from app.providers.blob_storage import INPUT_CONTAINER, SASGenerator, blob_url, parse_blob_url

BUCKET = "storage-test"
SIGNED_NAMES = ["a b.txt", "ü.txt", "p%q.txt", "theme-titles-test/Theme Name/1.0.mp3"]

ENV = {
    "azure": {"AZURE_STORAGE_CONNECTION_STRING": "STORAGE_TEST_AZURE_CONNECTION_STRING"},
    "s3": {
        "S3_ENDPOINT_URL": "STORAGE_TEST_S3_ENDPOINT_URL",
        "S3_ACCESS_KEY_ID": "STORAGE_TEST_S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY": "STORAGE_TEST_S3_SECRET_ACCESS_KEY",
    },
}
CLEARED = (
    "AZURE_STORAGE_CONNECTION_STRING",
    "AZURE_STORAGE_ACCOUNT_NAME",
    "AZURE_STORAGE_ACCOUNT_KEY",
    "ACCOUNTKEY",
    "STORAGE_BACKEND",
    "S3_ENDPOINT_URL",
    "S3_PUBLIC_ENDPOINT_URL",
    "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY",
    "S3_BUCKET_NAME",
    "AZURE_BLOB_SAS_ENABLED",
    "MAX_UPLOAD_FILE_BYTES",
)


def _clear_caches() -> None:
    get_settings.cache_clear()
    blob_storage._store.cache_clear()
    blob_storage.get_blob_storage_provider.cache_clear()


@pytest.fixture(params=sorted(ENV))
def backend(request, monkeypatch):
    names = ENV[request.param]
    missing = [test_name for test_name in names.values() if not os.environ.get(test_name)]
    if missing:
        message = f"{request.param} contract tests need {', '.join(missing)}"
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)
    for name in CLEARED:
        monkeypatch.delenv(name, raising=False)
    for name, test_name in names.items():
        monkeypatch.setenv(name, os.environ[test_name])
    if request.param == "s3":
        monkeypatch.setenv("STORAGE_BACKEND", "s3")
        monkeypatch.setenv("S3_BUCKET_NAME", BUCKET)
    _clear_caches()
    yield request.param
    _clear_caches()


@pytest.fixture
def provider(backend):
    return blob_storage.get_blob_storage_provider()


@pytest.fixture
def name():
    return f"contract/{uuid.uuid4().hex}.txt"


@pytest.fixture
async def http():
    async with httpx.AsyncClient() as client:
        yield client


async def test_upload_returns_the_plain_blob_url(provider, name):
    url = await provider.upload_file(BUCKET, name, b"hello", "text/plain")
    assert url == blob_url(BUCKET, name)
    assert parse_blob_url(url) == (BUCKET, name)


async def test_download_returns_the_uploaded_bytes(provider, name):
    await provider.upload_file(BUCKET, name, b"hello", "text/plain")
    assert await provider.download_file(BUCKET, name) == b"hello"
    assert await provider.download_from_url(blob_url(BUCKET, name)) == b"hello"


async def test_upload_overwrites_an_existing_blob(provider, name):
    await provider.upload_file(BUCKET, name, b"one")
    await provider.upload_file(BUCKET, name, b"two")
    assert await provider.download_file(BUCKET, name) == b"two"


async def test_upload_accepts_a_file_object(provider, name, tmp_path):
    path = tmp_path / "in.bin"
    path.write_bytes(b"from a file")
    with open(path, "rb") as fh:
        await provider.upload_file(BUCKET, name, fh)
    assert await provider.download_file(BUCKET, name) == b"from a file"


async def test_chunks_join_to_the_uploaded_bytes(provider, name):
    data = os.urandom(3 * 1024 * 1024 + 17)
    await provider.upload_file(BUCKET, name, data)
    chunks = [chunk async for chunk in await provider.download_chunks(BUCKET, name)]
    assert all(type(chunk) is bytes for chunk in chunks)
    assert b"".join(chunks) == data
    from_url = [chunk async for chunk in await provider.download_chunks_from_url(blob_url(BUCKET, name))]
    assert b"".join(from_url) == data


async def test_download_to_file_writes_the_blob(provider, name, tmp_path):
    data = os.urandom(1024 * 1024)
    await provider.upload_file(BUCKET, name, data)
    dest = tmp_path / "out.bin"
    await provider.download_from_url_to_file(blob_url(BUCKET, name), dest)
    assert dest.read_bytes() == data


async def test_blob_size_and_exists(provider, name):
    assert await provider.exists(BUCKET, name) is False
    await provider.upload_file(BUCKET, name, b"12345")
    assert await provider.blob_size(BUCKET, name) == 5
    assert await provider.exists(BUCKET, name) is True


async def test_missing_blob_raises_file_not_found(provider, name, tmp_path):
    with pytest.raises(FileNotFoundError):
        await provider.download_file(BUCKET, name)
    with pytest.raises(FileNotFoundError):
        await provider.download_chunks(BUCKET, name)
    with pytest.raises(FileNotFoundError):
        await provider.blob_size(BUCKET, name)
    with pytest.raises(FileNotFoundError):
        await provider.download_from_url_to_file(blob_url(BUCKET, name), tmp_path / "x")


@pytest.mark.parametrize("special", ["with space/a b.mp3", "ü/é,x+y.txt", "100%/done.txt"])
async def test_url_round_trip_for_names_that_need_encoding(provider, special):
    special = f"{uuid.uuid4().hex}/{special}"
    url = await provider.upload_file(BUCKET, special, b"data")
    assert parse_blob_url(url) == (BUCKET, special)
    assert await provider.download_from_url(url) == b"data"
    assert await provider.exists(BUCKET, special) is True


async def test_signed_get_returns_the_blob(provider, http, name):
    await provider.upload_file(BUCKET, name, b"signed", "text/plain")
    signed = await provider.get_sas_url_from_blob_url(blob_url(BUCKET, name))
    response = await http.get(signed)
    assert response.status_code == 200
    assert response.content == b"signed"
    assert response.headers["content-type"].startswith("text/plain")


async def test_signed_get_without_a_signature_is_refused(provider, http, name):
    await provider.upload_file(BUCKET, name, b"private")
    assert (await http.get(blob_url(BUCKET, name))).status_code in (401, 403, 404)


@pytest.mark.parametrize("special", SIGNED_NAMES)
async def test_signed_get_works_for_names_that_need_encoding(provider, http, special):
    await provider.upload_file(BUCKET, special, b"signed")
    response = await http.get(await provider.get_sas_url_from_blob_url(blob_url(BUCKET, special)))
    assert response.status_code == 200
    assert response.content == b"signed"


@pytest.mark.parametrize("special", SIGNED_NAMES)
async def test_signed_put_works_for_names_that_need_encoding(provider, http, special):
    signed = await provider.get_upload_sas_url(BUCKET, special)
    response = await http.put(signed, content=b"browser", headers={"x-ms-blob-type": "BlockBlob"})
    assert 200 <= response.status_code < 300
    assert await provider.download_file(BUCKET, special) == b"browser"


async def test_signed_put_with_the_azure_blob_header_uploads(provider, http, name):
    signed = await provider.get_upload_sas_url(BUCKET, name)
    response = await http.put(signed, content=b"browser", headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "text/plain"})
    assert 200 <= response.status_code < 300
    assert await provider.download_file(BUCKET, name) == b"browser"


async def test_upload_link_does_not_allow_a_read(provider, http, name):
    await provider.upload_file(BUCKET, name, b"private")
    signed = await provider.get_upload_sas_url(BUCKET, name)
    assert (await http.get(signed)).status_code in (401, 403, 405)


def test_sas_generator_signs_a_readable_link(provider, name):
    import asyncio

    asyncio.run(provider.upload_file(BUCKET, name, b"sync"))
    signed = SASGenerator().get_url_with_sas(blob_url(BUCKET, name))
    assert signed.startswith(blob_url(BUCKET, name) + "?")
    assert httpx.get(signed).content == b"sync"


def test_sas_generator_switch_off_returns_the_url(provider, name, monkeypatch):
    monkeypatch.setenv("AZURE_BLOB_SAS_ENABLED", "false")
    get_settings.cache_clear()
    assert SASGenerator().get_url_with_sas(blob_url(BUCKET, name)) == blob_url(BUCKET, name)


def test_own_blob_accepts_only_the_named_container_without_a_query(provider):
    url = blob_url(BUCKET, "a/b.txt")
    assert provider.own_blob(url, BUCKET) == (BUCKET, "a/b.txt")
    with pytest.raises(ValueError):
        provider.own_blob(url, "other")
    with pytest.raises(ValueError):
        provider.own_blob(url + "?sig=x", BUCKET)
    with pytest.raises(ValueError):
        provider.own_blob(blob_url(BUCKET, "a/../b.txt"), BUCKET)


async def test_check_upload_reads_the_size_from_storage(provider, name, monkeypatch):
    name = name.replace("contract/", "contract-")
    url = await provider.upload_file(INPUT_CONTAINER, name, b"12345")
    await provider.check_upload(url)
    monkeypatch.setenv("MAX_UPLOAD_FILE_BYTES", "4")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="smaller"):
        await provider.check_upload(url)


async def test_check_upload_rejects_other_extensions(provider):
    with pytest.raises(ValueError, match="Only .mp3 and .txt"):
        await provider.check_upload(blob_url(INPUT_CONTAINER, "a.pdf"))
