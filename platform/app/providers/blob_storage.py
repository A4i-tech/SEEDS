from __future__ import annotations

import asyncio
import functools
import logging
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO
from urllib.parse import quote, unquote, urlparse

import obstore
from azure.identity import DefaultAzureCredential
from azure.storage.blob import (
    BlobSasPermissions,
    BlobServiceClient,
    UserDelegationKey,
    generate_blob_sas,
)
from obstore.auth.azure import AzureCredentialProvider
from obstore.store import AzureStore, S3Store

from app.platform.settings import get_settings

logger = logging.getLogger(__name__)

INPUT_CONTAINER = "input-container"
OUTPUT_CONTAINER = "output-container"
UPLOAD_EXTENSIONS = (".mp3", ".txt")
_DELEGATION_KEY_LIFETIME = timedelta(hours=24)
_DELEGATION_REFRESH_MARGIN = timedelta(hours=2)
_delegation_lock = threading.Lock()
_delegation_key: tuple[str, UserDelegationKey, datetime] | None = None


def _azure_account() -> tuple[str, str, str]:
    settings = get_settings()
    if settings.azure_storage_connection_string:
        parts = dict(p.split("=", 1) for p in settings.azure_storage_connection_string.split(";") if p)
        name = parts["AccountName"]
        suffix = parts.get("EndpointSuffix", "core.windows.net")
        protocol = parts.get("DefaultEndpointsProtocol", "https")
        return name, parts["AccountKey"], parts.get("BlobEndpoint") or f"{protocol}://{name}.blob.{suffix}"
    name = settings.azure_storage_account_name
    return name, settings.accountkey or settings.azure_storage_account_key, f"https://{name}.blob.core.windows.net"


@functools.cache
def _store(container: str, public: bool = False) -> AzureStore | S3Store:
    settings = get_settings()
    options = {"allow_http": True}
    if settings.storage_backend == "s3":
        return S3Store(
            container,
            endpoint=settings.s3_public_endpoint_url if public else settings.s3_endpoint_url,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
            region=settings.s3_region,
            client_options=options,
        )
    name, key, endpoint = _azure_account()
    return AzureStore(
        container,
        account_name=name,
        account_key=key or None,
        endpoint=endpoint,
        credential_provider=None if key else AzureCredentialProvider(),
        client_options=options,
    )


def _endpoint() -> str:
    settings = get_settings()
    return settings.s3_public_endpoint_url if settings.storage_backend == "s3" else _azure_account()[2]


def blob_url(container: str, name: str) -> str:
    return f"{_endpoint().rstrip('/')}/{container}/{quote(name, safe='~/')}"


def parse_blob_url(url: str) -> tuple[str, str]:
    prefix = urlparse(_endpoint()).path.rstrip("/")
    container, _, name = unquote(urlparse(url).path).removeprefix(prefix).lstrip("/").partition("/")
    if not container or not name:
        raise ValueError(f"Invalid blob URL format: {url!r}")
    return container, name


def _get_delegation_key(account: str, endpoint: str) -> UserDelegationKey:
    global _delegation_key
    now = datetime.now(UTC)
    cached = _delegation_key
    if cached and cached[0] == account and cached[2] - now > _DELEGATION_REFRESH_MARGIN:
        return cached[1]
    with _delegation_lock:
        cached = _delegation_key
        if cached and cached[0] == account and cached[2] - now > _DELEGATION_REFRESH_MARGIN:
            return cached[1]
        expiry = now + _DELEGATION_KEY_LIFETIME
        client = BlobServiceClient(endpoint, credential=DefaultAzureCredential())
        try:
            udk = client.get_user_delegation_key(now - timedelta(minutes=5), expiry)
        finally:
            client.close()
        _delegation_key = (account, udk, expiry)
        return udk


def _sign(container: str, name: str, method: str, expiry_hours: int = 1) -> str:
    if get_settings().storage_backend == "s3":
        return obstore.sign(_store(container, public=True), method, name, timedelta(hours=expiry_hours))
    account, key, endpoint = _azure_account()
    now = datetime.now(UTC)
    sas = generate_blob_sas(
        account_name=account,
        container_name=container,
        blob_name=name,
        account_key=key or None,
        user_delegation_key=None if key else _get_delegation_key(account, endpoint),
        permission=BlobSasPermissions(read=method == "GET", create=method == "PUT", write=method == "PUT"),
        start=now - timedelta(minutes=5),
        expiry=now + timedelta(hours=expiry_hours),
    )
    return f"{blob_url(container, name)}?{sas}"


class BlobStorageProvider:
    async def upload_file(
        self,
        container: str,
        blob_name: str,
        data: bytes | IO[bytes] | Path,
        content_type: str = "application/octet-stream",
    ) -> str:
        await obstore.put_async(_store(container), blob_name, data, attributes={"Content-Type": content_type})
        logger.info("blob_storage: uploaded blob container=%s name=%s", container, blob_name)
        return blob_url(container, blob_name)

    async def download_file(self, container: str, blob_name: str) -> bytes:
        result = await obstore.get_async(_store(container), blob_name)
        return bytes(await result.bytes_async())

    async def download_chunks(self, container: str, blob_name: str) -> AsyncIterator[bytes]:
        result = await obstore.get_async(_store(container), blob_name)
        return (bytes(chunk) async for chunk in result.stream())

    async def blob_size(self, container: str, blob_name: str) -> int:
        return (await obstore.head_async(_store(container), blob_name))["size"]

    def own_blob(self, blob_url: str, container: str) -> tuple[str, str]:
        blob_container, blob_path = parse_blob_url(blob_url)
        if urlparse(blob_url).query or blob_container != container or ".." in blob_path.split("/"):
            raise ValueError(f"File must be in the {container} container of the platform storage account.")
        return blob_container, blob_path

    async def check_upload(self, blob_url: str) -> None:
        container, blob_path = self.own_blob(blob_url, INPUT_CONTAINER)
        if not blob_path.lower().endswith(UPLOAD_EXTENSIONS):
            raise ValueError("Only .mp3 and .txt files are allowed.")
        if await self.blob_size(container, blob_path) > get_settings().max_upload_file_bytes:
            raise ValueError(f"File must be {get_settings().max_upload_file_bytes} bytes or smaller.")

    async def download_chunks_from_url(self, blob_url: str) -> AsyncIterator[bytes]:
        return await self.download_chunks(*parse_blob_url(blob_url))

    async def exists(self, container: str, blob_name: str) -> bool:
        try:
            await self.blob_size(container, blob_name)
        except FileNotFoundError:
            return False
        return True

    async def download_from_url(self, blob_url: str) -> bytes:
        return await self.download_file(*parse_blob_url(blob_url))

    async def download_from_url_to_file(self, blob_url: str, dest: Path) -> None:
        container, blob_path = parse_blob_url(blob_url)
        result = await obstore.get_async(_store(container), blob_path)
        with open(dest, "wb") as fh:
            async for chunk in result.stream():
                fh.write(chunk)

    async def generate_sas_url(
        self, container: str, blob_name: str, expiry_hours: int = 1, method: str = "GET"
    ) -> str:
        url = await asyncio.to_thread(_sign, container, blob_name, method, expiry_hours)
        logger.info("blob_storage: generated SAS url container=%s name=%s expiry_hours=%d", container, blob_name, expiry_hours)
        return url

    async def get_sas_url_from_blob_url(self, blob_url: str, expiry_hours: int = 1) -> str:
        return await self.generate_sas_url(*parse_blob_url(blob_url), expiry_hours=expiry_hours)

    async def get_upload_sas_url(self, container: str, blob_name: str, expiry_hours: int = 1) -> str:
        return await self.generate_sas_url(container, blob_name, expiry_hours=expiry_hours, method="PUT")


class SASGenerator:
    def __init__(self) -> None:
        self._enabled: bool = get_settings().azure_blob_sas_enabled

    def get_url_with_sas(self, url: str) -> str:
        if not self._enabled:
            return url
        try:
            container, blob_path = parse_blob_url(url)
        except ValueError:
            logger.warning("SASGenerator: no container/blob in URL, returning unsigned: %s", url)
            return url
        return _sign(container, blob_path, "GET")


@functools.cache
def get_blob_storage_provider() -> BlobStorageProvider:
    return BlobStorageProvider()
