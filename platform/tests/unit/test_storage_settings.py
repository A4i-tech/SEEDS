from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.platform.settings import Settings

S3_ENV = {
    "S3_ENDPOINT_URL": "http://objectnode:17410",
    "S3_ACCESS_KEY_ID": "key",
    "S3_SECRET_ACCESS_KEY": "secret",
    "S3_BUCKET_NAME": "seeds",
}


@pytest.fixture(autouse=True)
def _clean_storage_env(monkeypatch):
    for name in ("STORAGE_BACKEND", "S3_PUBLIC_ENDPOINT_URL", "S3_REGION", *S3_ENV):
        monkeypatch.delenv(name, raising=False)


def _settings(monkeypatch, **env):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_backend_defaults_to_azure(monkeypatch) -> None:
    settings = _settings(monkeypatch)
    assert settings.storage_backend == "azure"
    assert settings.blob_container == settings.azure_storage_container


@pytest.mark.parametrize("value", ["mongodb", "S3", "Azure", "", "constructor"])
def test_unsupported_backend_names_the_value_and_the_fix(monkeypatch, value) -> None:
    with pytest.raises(ValidationError) as exc:
        _settings(monkeypatch, STORAGE_BACKEND=value)
    message = str(exc.value)
    assert f"STORAGE_BACKEND={value!r}" in message
    assert "'azure' or 's3'" in message


def test_s3_names_every_missing_setting(monkeypatch) -> None:
    with pytest.raises(ValidationError) as exc:
        _settings(monkeypatch, STORAGE_BACKEND="s3")
    message = str(exc.value)
    for name in S3_ENV:
        assert name in message


def test_s3_empty_value_counts_as_unset(monkeypatch) -> None:
    with pytest.raises(ValidationError, match="S3_SECRET_ACCESS_KEY"):
        _settings(monkeypatch, STORAGE_BACKEND="s3", **{**S3_ENV, "S3_SECRET_ACCESS_KEY": ""})


def test_s3_reads_the_bucket_name_as_the_container(monkeypatch) -> None:
    settings = _settings(monkeypatch, STORAGE_BACKEND="s3", **S3_ENV)
    assert settings.blob_container == "seeds"
    assert settings.s3_region == "us-east-1"


def test_s3_public_endpoint_defaults_to_the_endpoint(monkeypatch) -> None:
    assert _settings(monkeypatch, STORAGE_BACKEND="s3", **S3_ENV).s3_public_endpoint_url == S3_ENV["S3_ENDPOINT_URL"]
    settings = _settings(monkeypatch, STORAGE_BACKEND="s3", S3_PUBLIC_ENDPOINT_URL="https://files.example.com", **S3_ENV)
    assert settings.s3_public_endpoint_url == "https://files.example.com"


def test_azure_does_not_need_s3_settings(monkeypatch) -> None:
    assert _settings(monkeypatch, STORAGE_BACKEND="azure").storage_backend == "azure"


@pytest.mark.parametrize("conn", ["", "AccountName=acct", "AccountKey=a2V5", "UseDevelopmentStorage=true"])
def test_azure_without_account_or_valid_connection_string_names_the_settings_and_the_fix(monkeypatch, conn) -> None:
    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT_NAME", raising=False)
    with pytest.raises(ValidationError) as exc:
        _settings(monkeypatch, AZURE_STORAGE_CONNECTION_STRING=conn)
    message = str(exc.value)
    assert "AZURE_STORAGE_CONNECTION_STRING" in message
    assert "AZURE_STORAGE_ACCOUNT_NAME" in message
    assert "STORAGE_BACKEND=s3" in message


def test_azure_accepts_a_connection_string_with_name_and_key(monkeypatch) -> None:
    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT_NAME", raising=False)
    settings = _settings(monkeypatch, AZURE_STORAGE_CONNECTION_STRING="AccountName=acct;AccountKey=a2V5")
    assert settings.storage_backend == "azure"


def test_azure_accepts_an_account_name_alone(monkeypatch) -> None:
    assert _settings(monkeypatch, AZURE_STORAGE_ACCOUNT_NAME="acct").storage_backend == "azure"
