from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from app.providers import blob_storage
from app.providers.blob_storage import (
    BlobStorageProvider,
    SASGenerator,
    _azure_account,
    _get_delegation_key,
    _sign,
    blob_url,
    parse_blob_url,
)

AZURITE = (
    "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=a2V5PT0=;"
    "BlobEndpoint=http://127.0.0.1:23000/devstoreaccount1;"
)
S3_ENV = {
    "STORAGE_BACKEND": "s3",
    "S3_ENDPOINT_URL": "http://internal:9000",
    "S3_PUBLIC_ENDPOINT_URL": "https://files.example.com",
    "S3_ACCESS_KEY_ID": "k",
    "S3_SECRET_ACCESS_KEY": "s",
    "S3_BUCKET_NAME": "bucket",
}


def _env(monkeypatch, **values):
    for name in (
        "AZURE_STORAGE_CONNECTION_STRING",
        "AZURE_STORAGE_ACCOUNT_NAME",
        "AZURE_STORAGE_ACCOUNT_KEY",
        "ACCOUNTKEY",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


class TestAzureAccount:
    def test_connection_string_with_blob_endpoint(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=AZURITE)
        assert _azure_account() == (
            "devstoreaccount1",
            "a2V5PT0=",
            "http://127.0.0.1:23000/devstoreaccount1",
        )

    def test_connection_string_without_blob_endpoint_uses_defaults(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING="AccountName=acct;AccountKey=a2V5PT0=")
        assert _azure_account()[2] == "https://acct.blob.core.windows.net"

    def test_connection_string_endpoint_suffix_and_protocol(self, monkeypatch) -> None:
        _env(
            monkeypatch,
            AZURE_STORAGE_CONNECTION_STRING=(
                "DefaultEndpointsProtocol=http;AccountName=acct;AccountKey=a2V5PT0=;EndpointSuffix=core.chinacloudapi.cn"
            ),
        )
        assert _azure_account()[2] == "http://acct.blob.core.chinacloudapi.cn"

    def test_account_key_may_contain_equals_signs(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING="AccountName=acct;AccountKey=abc==")
        assert _azure_account()[1] == "abc=="

    def test_account_name_and_key(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct", AZURE_STORAGE_ACCOUNT_KEY="k")
        assert _azure_account() == ("acct", "k", "https://acct.blob.core.windows.net")

    def test_legacy_accountkey_wins_over_account_key(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct", AZURE_STORAGE_ACCOUNT_KEY="k", ACCOUNTKEY="legacy")
        assert _azure_account()[1] == "legacy"

    def test_account_name_only_has_no_key(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct")
        assert _azure_account() == ("acct", "", "https://acct.blob.core.windows.net")

    def test_connection_string_wins_over_account_name(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=AZURITE, AZURE_STORAGE_ACCOUNT_NAME="other")
        assert _azure_account()[0] == "devstoreaccount1"


class TestBlobUrl:
    def test_azure_url_uses_the_connection_string_endpoint(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=AZURITE)
        assert blob_url("c", "a/b.mp3") == "http://127.0.0.1:23000/devstoreaccount1/c/a/b.mp3"

    def test_azure_url_with_only_a_connection_string_has_a_host(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING="AccountName=acct;AccountKey=a2V5PT0=")
        assert blob_url("c", "x.mp3") == "https://acct.blob.core.windows.net/c/x.mp3"

    def test_s3_url_uses_the_public_endpoint(self, monkeypatch) -> None:
        _env(monkeypatch, **S3_ENV)
        assert blob_url("c", "x.mp3") == "https://files.example.com/c/x.mp3"

    def test_s3_public_endpoint_defaults_to_the_endpoint(self, monkeypatch) -> None:
        _env(monkeypatch, **{**S3_ENV, "S3_PUBLIC_ENDPOINT_URL": ""})
        assert blob_url("c", "x.mp3") == "http://internal:9000/c/x.mp3"

    def test_container_url_ends_with_a_slash(self, monkeypatch) -> None:
        _env(monkeypatch, **S3_ENV)
        assert blob_url("c", "") == "https://files.example.com/c/"

    @pytest.mark.parametrize("name", ["a b.mp3", "ü/é.txt", "100%.mp3", "a,b+c.mp3", "x/y/z.wav"])
    @pytest.mark.parametrize("backend", ["azure", "s3"])
    def test_round_trip(self, monkeypatch, backend, name) -> None:
        _env(monkeypatch, **(S3_ENV if backend == "s3" else {"AZURE_STORAGE_CONNECTION_STRING": AZURITE}))
        assert parse_blob_url(blob_url("c", name)) == ("c", name)


class TestParseBlobUrl:
    def test_container_and_nested_path(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct")
        assert parse_blob_url("https://acct.blob.core.windows.net/mycontainer/path/to/file.wav") == (
            "mycontainer",
            "path/to/file.wav",
        )

    def test_endpoint_path_prefix_is_dropped(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=AZURITE)
        assert parse_blob_url("http://127.0.0.1:23000/devstoreaccount1/c/a.mp3") == ("c", "a.mp3")

    def test_host_is_ignored(self, monkeypatch) -> None:
        _env(monkeypatch, **S3_ENV)
        assert parse_blob_url("https://anything.example.org/c/a.mp3") == ("c", "a.mp3")

    def test_percent_encoded_name_is_decoded(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct")
        assert parse_blob_url("https://acct.blob.core.windows.net/c/my%20file.mp3") == ("c", "my file.mp3")

    @pytest.mark.parametrize("url", ["https://acct.blob.core.windows.net/onlyone", "https://example.com/", ""])
    def test_url_without_container_and_blob_raises(self, monkeypatch, url) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct")
        with pytest.raises(ValueError, match="Invalid blob URL"):
            parse_blob_url(url)


class TestSASGenerator:
    def test_disabled_returns_the_url_unsigned(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_BLOB_SAS_ENABLED="false", AZURE_STORAGE_ACCOUNT_NAME="acct")
        url = "https://acct.blob.core.windows.net/container/file.wav"
        assert SASGenerator().get_url_with_sas(url) == url

    def test_url_without_container_and_blob_returns_unsigned(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct", AZURE_STORAGE_ACCOUNT_KEY="a2V5")
        url = "https://acct.blob.core.windows.net/onlyonepart"
        assert SASGenerator().get_url_with_sas(url) == url


def test_provider_singleton() -> None:
    from app.providers.blob_storage import get_blob_storage_provider

    assert get_blob_storage_provider() is get_blob_storage_provider()
    assert isinstance(get_blob_storage_provider(), BlobStorageProvider)


class TestSign:
    @pytest.mark.parametrize(("method", "permission"), [("GET", "r"), ("PUT", "cw")])
    def test_account_key_sas_carries_only_the_method_permission(self, monkeypatch, method, permission) -> None:
        _env(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=AZURITE)
        url = _sign("c", "a b.mp3", method)
        assert url.startswith("http://127.0.0.1:23000/devstoreaccount1/c/a%20b.mp3?")
        assert parse_qs(urlparse(url).query)["sp"] == [permission]

    def test_managed_identity_signs_with_the_cached_delegation_key(self, monkeypatch) -> None:
        _env(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct")
        key = object()
        with (
            patch.object(blob_storage, "_get_delegation_key", return_value=key) as get_key,
            patch.object(blob_storage, "generate_blob_sas", return_value="sig=x") as sas,
        ):
            url = _sign("c", "n.mp3", "GET")
        assert url == "https://acct.blob.core.windows.net/c/n.mp3?sig=x"
        get_key.assert_called_once_with("acct", "https://acct.blob.core.windows.net")
        assert sas.call_args.kwargs["user_delegation_key"] is key
        assert sas.call_args.kwargs["account_key"] is None


class TestDelegationKey:
    @pytest.fixture(autouse=True)
    def _reset(self, monkeypatch):
        monkeypatch.setattr(blob_storage, "_delegation_key", None)
        with patch.object(blob_storage, "BlobServiceClient") as client, patch.object(blob_storage, "DefaultAzureCredential"):
            client.return_value.get_user_delegation_key.side_effect = lambda *_: object()
            self.client = client.return_value
            yield

    def test_key_is_fetched_once_and_reused(self) -> None:
        assert _get_delegation_key("acct", "https://e") is _get_delegation_key("acct", "https://e")
        self.client.get_user_delegation_key.assert_called_once()
        self.client.close.assert_called_once()

    def test_key_close_to_expiry_is_renewed(self, monkeypatch) -> None:
        old = object()
        monkeypatch.setattr(blob_storage, "_delegation_key", ("acct", old, datetime.now(UTC) + timedelta(hours=1)))
        assert _get_delegation_key("acct", "https://e") is not old

    def test_key_of_another_account_is_not_reused(self, monkeypatch) -> None:
        other = object()
        monkeypatch.setattr(blob_storage, "_delegation_key", ("other", other, datetime.now(UTC) + timedelta(hours=20)))
        assert _get_delegation_key("acct", "https://e") is not other
