from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError as PydanticValidationError

from app.consumers.base_consumer import PermanentError
from app.consumers.textbook_remediation_consumer import _resolve_models
from app.models.model_config import ModelTask
from app.models.remediation_job import RemediationJob
from app.models.requests.model_config_requests import (
    ModelConfigCreate,
    ModelConfigUpdate,
    TaskModelInput,
)
from app.platform.error_handling import ConfigurationError, ValidationError
from app.platform.settings import get_settings
from app.repositories.model_config_repository import ModelConfigRepository
from app.services.model_config_service import ModelConfigService
from tests.support.mongomock_async import AsyncMongoMockClient

KEY = "sk-" + "q" * 20 + "abcd"


@pytest.fixture(autouse=True)
def _fernet_key(monkeypatch):
    monkeypatch.setenv("BYOK_ENCRYPTION_KEY", Fernet.generate_key().decode())


@pytest.fixture
def db():
    return AsyncMongoMockClient()["test_seeds"]


def _task(model: str, key: str | None = KEY, **extra) -> dict[ModelTask, TaskModelInput]:
    return {ModelTask.OCR: TaskModelInput(model=model, engine="mistral", api_key=key, **extra)}


async def _seed(service, language, subject):
    await service.create("t1", ModelConfigCreate(language=language, subject=subject, tasks=_task(f"{language}/{subject}")))


@pytest.mark.parametrize(
    ("language", "subject", "expected"),
    [
        ("kn", "science", "kn/science"),
        ("hi", "science", "None/science"),
        ("kn", "maths", "kn/None"),
        ("ta", "history", None),
        ("auto", "history", None),
        ("auto", "science", "None/science"),
        ("AUTO", "maths", None),
        ("detecting", "science", "None/science"),
    ],
)
async def test_lookup_precedence(db, language, subject, expected):
    service = ModelConfigService(db)
    for pair in (("kn", "science"), (None, "science"), ("kn", None)):
        await _seed(service, *pair)
    resolver = await service.resolver_for("t1", language, subject)
    assert (resolver.models["ocr"] if resolver else None) == expected


async def test_subject_match_beats_language_match(db):
    service = ModelConfigService(db)
    await _seed(service, None, "science")
    await _seed(service, "kn", None)
    assert (await service.resolver_for("t1", "kn", "science")).models["ocr"] == "None/science"


async def test_other_tenant_entry_is_not_used(db):
    service = ModelConfigService(db)
    await _seed(service, "kn", "science")
    assert await service.resolver_for("t2", "kn", "science") is None


async def test_key_is_encrypted_at_rest_and_masked_in_output(db):
    service = ModelConfigService(db)
    created = await service.create("t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m")))
    raw = await db[ModelConfigRepository.COLLECTION_NAME].find_one({})
    assert KEY not in str(raw)
    assert raw["tasks"]["ocr"]["api_key_encrypted"]
    assert created.tasks[ModelTask.OCR].api_key_masked == "****abcd"
    assert KEY not in created.model_dump_json()
    assert KEY not in (await service.list_configs("t1")).model_dump_json()


async def test_resolver_decrypts_key_and_aliases_drop_text_figures(db):
    service = ModelConfigService(db)
    await _seed(service, "kn", "science")
    resolver = await service.resolver_for("t1", "kn", "science")
    for task in ("ocr", "drop_text_figures"):
        assert resolver(task, None).key() == KEY
    assert resolver("verify", None) is None
    assert KEY not in repr(resolver("ocr", None))


async def test_update_without_key_keeps_stored_key(db):
    service = ModelConfigService(db)
    created = await service.create("t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m1")))
    updated = await service.update("t1", created.config_id, ModelConfigUpdate(tasks=_task("m2", key=None)))
    assert updated.tasks[ModelTask.OCR].api_key_masked == "****abcd"
    assert (await service.resolver_for("t1", "kn", None))("ocr", None).key() == KEY


async def test_base_url_without_key_is_rejected(db):
    with pytest.raises(ValidationError):
        await ModelConfigService(db).create(
            "t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m", key=None, base_url="https://x.example"))
        )


async def test_changing_base_url_without_new_key_is_rejected(db):
    service = ModelConfigService(db)
    created = await service.create(
        "t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m", base_url="https://a.example"))
    )
    with pytest.raises(ValidationError, match="new API key"):
        await service.update("t1", created.config_id, ModelConfigUpdate(tasks=_task("m", key=None, base_url="https://b.example")))
    kept = await service.update("t1", created.config_id, ModelConfigUpdate(tasks=_task("m2", key=None, base_url="https://a.example")))
    assert kept.tasks[ModelTask.OCR].model == "m2"


async def test_short_key_is_not_masked_with_its_tail(db):
    created = await ModelConfigService(db).create(
        "t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m", key="x" * 19))
    )
    assert created.tasks[ModelTask.OCR].api_key_masked is None


async def test_undecryptable_key_is_a_permanent_error_with_a_message(db, monkeypatch):
    service = ModelConfigService(db)
    await _seed(service, "kn", "science")
    monkeypatch.setattr(get_settings(), "byok_encryption_key", Fernet.generate_key().decode())
    with pytest.raises(PermanentError, match="Re-enter the API key"):
        await service.resolver_for("t1", "kn", "science")


async def test_missing_encryption_key_is_a_permanent_error_with_a_message(db, monkeypatch):
    service = ModelConfigService(db)
    await _seed(service, "kn", "science")
    monkeypatch.setattr(get_settings(), "byok_encryption_key", "")
    with pytest.raises(PermanentError, match="BYOK_ENCRYPTION_KEY is not set"):
        await service.resolver_for("t1", "kn", "science")


async def test_saving_a_key_without_encryption_key_is_a_configuration_error(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "byok_encryption_key", "")
    with pytest.raises(ConfigurationError, match="BYOK_ENCRYPTION_KEY is not set"):
        await ModelConfigService(db).create("t1", ModelConfigCreate(language="kn", subject=None, tasks=_task("m")))


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.com",
        "https://localhost",
        "https://app.localhost/v1",
        "https://127.0.0.1",
        "https://10.0.0.5",
        "https://172.16.0.1",
        "https://192.168.1.1",
        "https://169.254.169.254/latest",
        "https://0.0.0.0",
        "https://[::1]",
        "https://[::ffff:169.254.169.254]",
        "https://2130706433",
        "https://8.8.8.8",
        "https://[64:ff9b::7f00:1]",
        "https://[64:ff9b::a9fe:a9fe]",
        "https://[::ffff:0:7f00:1]",
        "https://[2002:7f00:1::]",
    ],
)
def test_base_url_must_be_public_https(url):
    with pytest.raises(PydanticValidationError):
        TaskModelInput(base_url=url, api_key=KEY)


@pytest.mark.parametrize("url", ["https://api.example.com", "https://api.example.com:8443/v1"])
def test_public_https_base_url_is_accepted(url):
    assert TaskModelInput(base_url=url, api_key=KEY).base_url


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_api_key_is_rejected(key):
    with pytest.raises(PydanticValidationError):
        TaskModelInput(api_key=key)


def test_api_key_and_names_are_stripped_and_capped():
    item = TaskModelInput(engine=" mistral ", model=" m ", api_key=f" {KEY} ")
    assert (item.engine, item.model, item.api_key.get_secret_value()) == ("mistral", "m", KEY)
    for bad in ({"engine": "x" * 201}, {"model": "x" * 201}, {"api_key": "x" * 513}):
        with pytest.raises(PydanticValidationError):
            TaskModelInput(**bad)


def test_empty_tasks_are_rejected():
    with pytest.raises(PydanticValidationError, match="at least one task"):
        ModelConfigUpdate(tasks={})
    with pytest.raises(PydanticValidationError, match="at least one task"):
        ModelConfigCreate(language="kn", tasks={})


def test_subject_is_capped():
    with pytest.raises(PydanticValidationError):
        ModelConfigCreate(language="kn", subject="x" * 101, tasks=_task("m"))


def test_scope_needs_language_or_subject():
    with pytest.raises(ValueError, match="language, a subject"):
        ModelConfigCreate(language=None, subject=" ", tasks=_task("m"))


async def test_job_models_hold_names_but_no_key(db):
    service = ModelConfigService(db)
    await _seed(service, "kn", "science")
    resolver = await service.resolver_for("t1", "kn", "science")
    job = RemediationJob(
        job_id="j", tenant_id="t1", source_name="b.pdf", source_url="u", language="kn", status="running", stage="ocr",
    )
    models = _resolve_models(job, resolver)
    assert models.ocr == "kn/science"
    assert KEY not in models.model_dump_json()
