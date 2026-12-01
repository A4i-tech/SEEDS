"""
Azure Blob Storage provider.

Ported from backend-server/src/services/BlobService.js.

SECURITY:
  - SAS tokens are NEVER logged.
  - Connection string / account key are never returned to callers.
  - Short expiry defaults (1 hour) to minimise token exposure window.

``BlobStorageProvider`` uses the ``azure.storage.blob.aio`` async client so
upload/download/delete/user-delegation-key calls never block the event loop
(see A4i-tech/.github#430). ``SASGenerator`` below stays on the synchronous
``azure.storage.blob`` client since it is called from the non-async Vonage
NCCO-building code path (``VonageStreamAction.get()`` / ``ActionAccumulator``).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO
from urllib.parse import unquote, urlparse

from azure.core.exceptions import ClientAuthenticationError, HttpResponseError
from azure.identity import DefaultAzureCredential
from azure.identity.aio import DefaultAzureCredential as AsyncDefaultAzureCredential
from azure.storage.blob import (
    BlobSasPermissions,
    ContentSettings,
    UserDelegationKey,
    generate_blob_sas,
)
from azure.storage.blob import BlobServiceClient as SyncBlobServiceClient
from azure.storage.blob.aio import BlobServiceClient, ContainerClient, StorageStreamDownloader

from app.platform.settings import get_settings

logger = logging.getLogger(__name__)

INPUT_CONTAINER = "input-container"
OUTPUT_CONTAINER = "output-container"
UPLOAD_EXTENSIONS = (".mp3", ".txt")


class BlobStorageProvider:
    """Async-capable wrapper around Azure Blob Service Client.

    Initialises credentials from settings in priority order:
      1. azure_storage_connection_string
      2. azure_storage_account_name + azure_storage_account_key  (shared-key SAS)
      3. DefaultAzureCredential  (managed identity / user delegation SAS)
    """

    def __init__(self) -> None:
        settings = get_settings()
        self._account_name: str = settings.azure_storage_account_name
        self._account_key: str = settings.azure_storage_account_key
        self._use_shared_key: bool = bool(self._account_key)

        conn_str = settings.azure_storage_connection_string
        if conn_str:
            self._client = BlobServiceClient.from_connection_string(
                conn_str, max_single_put_size=4 * 1024 * 1024, max_single_get_size=4 * 1024 * 1024
            )
        elif self._account_name and self._account_key:
            self._client = BlobServiceClient(
                account_url=f"https://{self._account_name}.blob.core.windows.net",
                credential=self._account_key,
                max_single_put_size=4 * 1024 * 1024,
                max_single_get_size=4 * 1024 * 1024,
            )
        else:
            credential = AsyncDefaultAzureCredential()
            self._use_shared_key = False
            self._client = BlobServiceClient(
                account_url=f"https://{self._account_name}.blob.core.windows.net",
                credential=credential,
                max_single_put_size=4 * 1024 * 1024,
                max_single_get_size=4 * 1024 * 1024,
            )

    # ------------------------------------------------------------------
    # Container helpers
    # ------------------------------------------------------------------

    def get_container_client(self, container: str) -> ContainerClient:
        """Return a ContainerClient for *container*."""
        return self._client.get_container_client(container)

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------

    async def upload_file(
        self,
        container: str,
        blob_name: str,
        data: bytes | IO[bytes],
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload *data* to *container*/*blob_name* and return the blob URL.

        *data* may be raw bytes or a readable binary stream — the Azure SDK
        streams a file-like object in chunks rather than buffering it whole.

        Raises on failure; caller is responsible for cleanup.
        """
        container_client = self._client.get_container_client(container)
        blob_client = container_client.get_blob_client(blob_name)
        await blob_client.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        url: str = blob_client.url
        logger.info("blob_storage: uploaded blob container=%s name=%s", container, blob_name)
        return url

    async def download_file(self, container: str, blob_name: str) -> bytes:
        """Download blob *blob_name* from *container* and return raw bytes."""
        container_client = self._client.get_container_client(container)
        blob_client = container_client.get_blob_client(blob_name)
        stream = await blob_client.download_blob()
        data: bytes = await stream.readall()
        logger.debug("blob_storage: downloaded blob container=%s name=%s size=%d", container, blob_name, len(data))
        return data

    async def download_chunks(self, container: str, blob_name: str) -> AsyncIterator[bytes]:
        container_client = self._client.get_container_client(container)
        blob_client = container_client.get_blob_client(blob_name)
        stream = await blob_client.download_blob()
        return self._release_after(stream)

    @staticmethod
    async def _release_after(stream: StorageStreamDownloader) -> AsyncIterator[bytes]:
        chunks = stream.chunks()
        try:
            async for chunk in chunks:
                yield chunk
        finally:
            aclose = getattr(chunks, "aclose", None)
            if aclose is not None:
                await aclose()

    async def blob_size(self, container: str, blob_name: str) -> int:
        blob_client = self._client.get_container_client(container).get_blob_client(blob_name)
        return (await blob_client.get_blob_properties()).size

    def own_blob(self, blob_url: str, container: str) -> tuple[str, str]:
        parsed = urlparse(blob_url)
        blob_container, blob_path = _parse_blob_url(blob_url)
        if (
            parsed.netloc != urlparse(self._client.url).netloc
            or parsed.query
            or blob_container != container
            or ".." in blob_path.split("/")
        ):
            raise ValueError(f"File must be in the {container} container of the platform storage account.")
        return blob_container, blob_path

    async def check_upload(self, blob_url: str) -> None:
        container, blob_path = self.own_blob(blob_url, INPUT_CONTAINER)
        if not blob_path.lower().endswith(UPLOAD_EXTENSIONS):
            raise ValueError("Only .mp3 and .txt files are allowed.")
        if await self.blob_size(container, blob_path) > get_settings().max_upload_file_bytes:
            raise ValueError(f"File must be {get_settings().max_upload_file_bytes} bytes or smaller.")

    async def download_chunks_from_url(self, blob_url: str) -> AsyncIterator[bytes]:
        container, blob_path = _parse_blob_url(blob_url)
        return await self.download_chunks(container, blob_path)

    async def exists(self, container: str, blob_name: str) -> bool:
        """Return True if *blob_name* already exists in *container*."""
        container_client = self._client.get_container_client(container)
        blob_client = container_client.get_blob_client(blob_name)
        return await blob_client.exists()

    async def download_from_url(self, blob_url: str) -> bytes:
        """Download a blob given its full Azure URL and return raw bytes."""
        container, blob_path = _parse_blob_url(blob_url)
        return await self.download_file(container, blob_path)

    async def download_from_url_to_file(self, blob_url: str, dest: Path) -> None:
        container, blob_path = _parse_blob_url(blob_url)
        container_client = self._client.get_container_client(container)
        blob_client = container_client.get_blob_client(blob_path)
        downloader = await blob_client.download_blob()
        with open(dest, "wb") as fh:
            await downloader.readinto(fh)

    async def delete_blob(self, container: str, blob_name: str) -> bool:
        """Delete blob *blob_name* from *container*.

        Returns True if deleted, False if not found.
        """
        try:
            container_client = self._client.get_container_client(container)
            blob_client = container_client.get_blob_client(blob_name)
            await blob_client.delete_blob(delete_snapshots="include")
            logger.info("blob_storage: deleted blob container=%s name=%s", container, blob_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("blob_storage: delete failed container=%s name=%s — %s", container, blob_name, exc)
            return False

    async def generate_sas_url(
        self,
        container: str,
        blob_name: str,
        expiry_hours: int = 1,
        read: bool = True,
        write: bool = False,
    ) -> str:
        """Return a SAS URL for *container*/*blob_name*.

        SECURITY: SAS token string is never logged.
        """
        now = datetime.now(UTC)
        start = now - timedelta(minutes=5)   # small clock-skew buffer
        expiry = now + timedelta(hours=expiry_hours)

        permissions = BlobSasPermissions(read=read, write=write)

        if self._use_shared_key and self._account_key:
            sas_token = generate_blob_sas(
                account_name=self._account_name,
                container_name=container,
                blob_name=blob_name,
                account_key=self._account_key,
                permission=permissions,
                expiry=expiry,
                start=start,
            )
        else:
            # User delegation SAS via managed identity
            user_delegation_key = await self._client.get_user_delegation_key(start, expiry)
            sas_token = generate_blob_sas(
                account_name=self._account_name,
                container_name=container,
                blob_name=blob_name,
                user_delegation_key=user_delegation_key,
                permission=permissions,
                expiry=expiry,
                start=start,
            )

        blob_url = (
            f"https://{self._account_name}.blob.core.windows.net"
            f"/{container}/{blob_name}"
        )
        # Intentionally NOT logging the full URL with token attached
        logger.info("blob_storage: generated SAS url container=%s name=%s expiry_hours=%d", container, blob_name, expiry_hours)
        return f"{blob_url}?{sas_token}"

    async def get_sas_url_from_blob_url(self, blob_url: str, expiry_hours: int = 1) -> str:
        """Given a full Azure Blob URL, return a new read-only SAS URL.

        Mirrors BlobService.getURLWithSAS from the JS implementation.
        """
        container, blob_path = _parse_blob_url(blob_url)
        return await self.generate_sas_url(container, blob_path, expiry_hours=expiry_hours)

    async def get_upload_sas_url(
        self,
        container: str,
        blob_name: str,
        expiry_hours: int = 1,
    ) -> str:
        """Return a read-write SAS URL for direct client upload.

        Mirrors BlobService.getUploadSASToken from the JS implementation.
        """
        return await self.generate_sas_url(
            container, blob_name, expiry_hours=expiry_hours, read=True, write=True
        )

    def extract_blob_path_without_extension(self, blob_url: str) -> str:
        """Extract blob path (after container) without file extension.

        Mirrors BlobService.extractBlobPathWithoutExtension.
        """
        _container, blob_path = _parse_blob_url(blob_url)
        # Strip last extension
        dot_pos = blob_path.rfind(".")
        if dot_pos > 0:
            return blob_path[:dot_pos]
        return blob_path


# ---------------------------------------------------------------------------
# SASGenerator — synchronous wrapper used by VonageStreamAction.get()
# ---------------------------------------------------------------------------


_DELEGATION_KEY_LIFETIME = timedelta(hours=24)
_DELEGATION_REFRESH_MARGIN = timedelta(hours=2)
_delegation_lock = threading.Lock()
_delegation_key: tuple[str, UserDelegationKey, datetime] | None = None


class SASGenerator:
    """Synchronous SAS URL generator for use in Vonage action get() calls.

    Mirrors IVRv2/app/utils/sas_gen.py SASGen.get_url_with_sas().
    Falls back to returning the original URL when Azure storage is disabled.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self._account_name: str = settings.azure_storage_account_name
        self._account_key: str = settings.accountkey or settings.azure_storage_account_key
        self._azure_enabled: bool = settings.azure_blob_sas_enabled
        self._sas_expiry_hours: int = 1
        self._use_account_key: bool = bool(self._account_name and self._account_key)

    def _get_delegation_key(self) -> UserDelegationKey:
        global _delegation_key
        now = datetime.now(UTC)
        cached = _delegation_key
        if cached and cached[0] == self._account_name and cached[2] - now > _DELEGATION_REFRESH_MARGIN:
            return cached[1]
        with _delegation_lock:
            cached = _delegation_key
            if cached and cached[0] == self._account_name and cached[2] - now > _DELEGATION_REFRESH_MARGIN:
                return cached[1]
            expiry = now + _DELEGATION_KEY_LIFETIME
            client = SyncBlobServiceClient(
                account_url=f"https://{self._account_name}.blob.core.windows.net",
                credential=DefaultAzureCredential(),
            )
            try:
                udk = client.get_user_delegation_key(now - timedelta(minutes=5), expiry)
            finally:
                client.close()
            _delegation_key = (self._account_name, udk, expiry)
            return udk

    def get_url_with_sas(self, url: str) -> str:  # noqa: C901
        """Return *url* with a read SAS token appended. Raises on failure."""
        global _delegation_key
        if not self._azure_enabled:
            return url
        decoded_url = unquote(url)
        parsed = urlparse(decoded_url)
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            logger.warning("SASGenerator: no container/blob in URL, returning unsigned: %s", url)
            return url
        container_name = parts[0]
        blob_path = "/".join(parts[1:])

        expiry = datetime.now(UTC) + timedelta(hours=self._sas_expiry_hours)
        start = datetime.now(UTC) - timedelta(minutes=5)

        try:
            if self._use_account_key:
                sas_token = generate_blob_sas(
                    account_name=self._account_name,
                    container_name=container_name,
                    blob_name=blob_path,
                    account_key=self._account_key,
                    permission=BlobSasPermissions(read=True),
                    expiry=expiry,
                    start=start,
                )
            else:
                udk = self._get_delegation_key()
                sas_token = generate_blob_sas(
                    account_name=self._account_name,
                    container_name=container_name,
                    blob_name=blob_path,
                    user_delegation_key=udk,
                    permission=BlobSasPermissions(read=True),
                    expiry=expiry,
                    start=start,
                )
        except (ClientAuthenticationError, HttpResponseError) as exc:
            with _delegation_lock:
                if _delegation_key and _delegation_key[0] == self._account_name:
                    _delegation_key = None
            logger.error("SASGenerator: failed to generate SAS URL — %s", exc)
            raise
        except Exception as exc:
            logger.error("SASGenerator: failed to generate SAS URL — %s", exc)
            raise

        blob_base = f"https://{self._account_name}.blob.core.windows.net/{container_name}/{blob_path}"
        return f"{blob_base}?{sas_token}"


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


_provider: BlobStorageProvider | None = None


def get_blob_storage_provider() -> BlobStorageProvider:
    """Return the process-wide BlobStorageProvider singleton.

    Reuses one aio BlobServiceClient (and its aiohttp session) across calls
    instead of opening a new session per request.
    """
    global _provider
    if _provider is None:
        _provider = BlobStorageProvider()
    return _provider


def _parse_blob_url(blob_url: str) -> tuple[str, str]:
    """Parse an Azure Blob Storage URL into (container_name, blob_path).

    Raises ValueError on invalid URL format.
    """

    parsed = urlparse(blob_url)
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Invalid blob URL format: {blob_url!r}")
    container = parts[0]
    blob_path = "/".join(parts[1:])
    return container, blob_path
