"""Root conftest — ensures a clean settings cache for every test module."""

from __future__ import annotations

import os

import pytest

# Ensure PASSWORD_SALT_ROUNDS is always a valid bcrypt value (4 = minimum, fast for tests)
os.environ.setdefault("PASSWORD_SALT_ROUNDS", "4")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tests-32chars!!")
os.environ.setdefault("APP_MODE", "api")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("MONGO_DB_CONNECTION_STRING", "")
os.environ.setdefault("DB_CONNECTION", "")
os.environ.setdefault("AUTH_TYPE", "jwt")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")
os.environ.setdefault("TTS_PROVIDER", "openai")
os.environ.setdefault("TTS_MODEL", "tts-1")
os.environ.setdefault("TTS_VOICE", "alloy")
os.environ.setdefault("TTS_API_KEY", "test-key")
os.environ.setdefault("AZURE_SERVICE_BUS_CONNECTION_STRING", "Endpoint=sb://test/;SharedAccessKeyName=k;SharedAccessKey=v")
os.environ.setdefault("TRANSLATION_MODEL", "test-model")
os.environ.setdefault("AZURE_STORAGE_ACCOUNT_NAME", "testaccount")
os.environ.setdefault(
    "APPLICATIONINSIGHTS_CONNECTION_STRING",
    "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://fake.example.com/",
)


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    from tests.support.fake_redis import FakeRedis

    redis = FakeRedis()
    monkeypatch.setattr("app.services.translation_service.get_redis_client", lambda: redis)
    return redis


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Clear the lru_cache on get_settings before each test to prevent cache poisoning."""
    from app.platform.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
