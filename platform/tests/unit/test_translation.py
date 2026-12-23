
from __future__ import annotations

import pytest

from app.models.requests.translation_requests import ExtractItem, ExtractRequest
from app.platform.error_handling import NotFoundError
from app.providers.translation_provider import (
    TransientTranslationError,
    TranslationProvider,
)
from app.repositories.translation_repository import TranslationRepository
from app.services.placeholder_protector import mask, unmask
from app.services.translation_service import TranslationService
from tests.support.fake_redis import FakeRedis
from tests.support.mongomock_async import AsyncMongoMockClient


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["test_seeds"]


@pytest.fixture
def translation_repo(mock_db):
    return TranslationRepository(mock_db)


class _FakeProvider(TranslationProvider):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        self.calls.append((text, source_lang, target_lang))
        return f"[{target_lang}] {text}"


@pytest.fixture
def fake_provider():
    return _FakeProvider()


TENANT = "tenant-1"


@pytest.fixture
async def translation_service(mock_db, fake_provider):
    await mock_db["websites"].insert_many(
        [
            {"site_id": "site1", "status": "Active", "tenant_id": TENANT, "languages": [{"code": "hi"}]},
            {"site_id": "site2", "status": "Active", "tenant_id": TENANT},
            {"site_id": "s1", "status": "Active", "tenant_id": TENANT},
        ]
    )
    return TranslationService(mock_db, lambda: fake_provider, FakeRedis(), enforce_lang_validation=False)


@pytest.mark.parametrize(
    "text",
    [
        "Hello {name}, welcome!",
        "Hello {{name}}, you have %s new messages",
        "Click <a href='/x'>here</a> to continue",
        "See [our docs](https://example.com) for more",
        "![logo](https://example.com/logo.png)",
        "No placeholders at all",
        "",
    ],
)
def test_mask_unmask_round_trip(text):
    masked, mapping = mask(text)
    assert unmask(masked, mapping) == text


def test_mask_replaces_placeholders_with_tokens():
    masked, mapping = mask("Hello {name}!")
    assert "{name}" not in masked
    assert len(mapping) == 1


def test_mask_is_noop_for_plain_text():
    masked, mapping = mask("Namaste")
    assert masked == "Namaste"
    assert mapping == {}


async def test_ensure_indexes_creates_translation_memory_index(mock_db):
    await TranslationRepository.ensure_indexes(mock_db)
    await TranslationRepository.ensure_indexes(mock_db)

    indexes = await mock_db[TranslationRepository.COLLECTION].index_information()

    assert indexes["site_id_1_source_lang_1_source_text_1"]["key"] == [
        ("site_id", 1),
        ("source_lang", 1),
        ("source_text", 1),
    ]


async def test_save_translation_then_find_by_keys(translation_repo):
    await translation_repo.upsert_source("site1", "/home", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/home", "t1", "hi", "Namaste", "AzureTranslationProvider")

    docs = await translation_repo.find_by_keys("site1", ["t1"])
    assert len(docs) == 1
    assert docs[0]["translations"]["hi"]["text"] == "Namaste"
    assert docs[0]["translations"]["hi"]["provider"] == "AzureTranslationProvider"


async def _seeded_translation_id(translation_repo, translation_service):
    await translation_service.extract_items(
        "site1",
        [ExtractItem(key="t1", text="Hello", route="/home", source_lang="en")],
    )
    docs = await translation_repo.find_by_route("site1", "/home")
    return str(docs[0]["_id"])


async def test_get_or_translate_skips_item_on_transient_failure(
    translation_repo, translation_service, monkeypatch
):
    await _seeded_translation_id(translation_repo, translation_service)

    async def _boom(*args, **kwargs):
        raise TransientTranslationError("429 rate limited")

    monkeypatch.setattr(translation_service._provider, "translate", _boom)

    result = await translation_service.get_or_translate("site1", "/home", "hi")
    assert result == {"t1": "Hello"}

    docs = await translation_repo.find_by_route("site1", "/home")
    assert docs[0].get("translations", {}) == {}


async def test_get_analytics_counts_across_pending_approved_ai_and_tm(translation_repo, translation_service):
    id1 = await _seeded_translation_id(translation_repo, translation_service)
    await translation_service.get_or_translate("site1", "/home", "hi")
    await translation_service.approve_translation(id1, TENANT, "hi", "reviewer@example.com")

    await translation_service.extract_items(
        "site1", [ExtractItem(key="t2", text="Goodbye", route="/bye", source_lang="en")]
    )
    await translation_service.get_or_translate("site1", "/bye", "hi")

    await translation_service.extract_items(
        "site1", [ExtractItem(key="t3", text="Hello", route="/about", source_lang="en")]
    )
    await translation_service.get_or_translate("site1", "/about", "hi")

    analytics = await translation_repo.get_analytics()
    assert analytics == {
        "total_translations": 3,
        "approved_translations": 2,
        "pending_translations": 1,
        "ai_generated_translations": 2,
        "translation_memory_reused_translations": 1,
    }


async def test_find_by_site_and_analytics_enforce_row_cap(
    monkeypatch, translation_repo, translation_service
):
    from app.repositories import translation_repository

    monkeypatch.setattr(translation_repository, "MAX_TRANSLATION_ROWS", 3)

    await translation_service.extract_items(
        "site1",
        [
            ExtractItem(key=f"t{i}", text=f"Text {i}", route="/home", source_lang="en")
            for i in range(5)
        ],
    )

    docs = await translation_repo.find_by_site("site1")
    assert len(docs) == 3

    analytics = await translation_repo.get_analytics("site1")
    assert analytics["total_translations"] == 5
    assert analytics["ai_generated_translations"] <= 3


async def test_runtime_batch_per_item_gate_uses_per_language_status_not_doc_level(mock_db):
    await mock_db["websites"].insert_one({"site_id": "site1", "status": "Active"})

    class _BatchFailsProvider(TranslationProvider):
        async def translate(self, text, source_lang, target_lang):
            return f"[{target_lang}] {text}"

        async def translate_batch(self, texts, source_lang, target_lang):
            raise ValueError("force the per-item fallback path")

    service = TranslationService(
        mock_db,
        lambda: _BatchFailsProvider(),
        FakeRedis(),
        enforce_lang_validation=False,
    )
    repo = TranslationRepository(mock_db)
    await repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await mock_db["translations"].update_one(
        {"site_id": "site1", "route": "/h", "key": "t1"},
        {"$set": {
            "status": "approved",
            "translations.ta": {"text": "[ta] Hello", "status": "approved"},
        }},
    )

    result = await service.runtime_translate("site1", "/h", "hi")

    assert result == {"t1": "Hello"}
    doc = (await repo.find_by_route("site1", "/h"))[0]
    assert doc["translations"]["hi"]["status"] == "pending"
    assert doc["translations"]["hi"]["text"] == "[hi] Hello"


async def test_bulk_approve_pending_approves_all_pending_and_skips_approved(
    translation_repo, translation_service
):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    await translation_repo.save_translation("site1", "/h", "t1", "mr", "[mr] Hello", "P")
    await translation_repo.upsert_source("site1", "/h", "t2", "en", "World")
    await translation_repo.save_translation("site1", "/h", "t2", "ta", "[ta] World", "P")
    t2 = next(d for d in await translation_repo.find_by_route("site1", "/h") if d["key"] == "t2")
    await translation_service.approve_translation(str(t2["_id"]), TENANT, "ta", "rev@example.com")

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com")
    assert res == {"approved": 2, "skipped": 1, "failed": 0}

    docs = {d["key"]: d for d in await translation_repo.find_by_route("site1", "/h")}
    assert docs["t1"]["translations"]["hi"]["status"] == "approved"
    assert docs["t1"]["translations"]["mr"]["status"] == "approved"
    assert docs["t2"]["translations"]["ta"]["status"] == "approved"

    versions = {
        d["key"]: await translation_service.get_version_history(str(d["_id"]), TENANT) for d in docs.values()
    }
    assert len(versions["t1"]) == 2
    assert {v["version"] for v in versions["t1"]} == {1, 2}
    v1, v2 = sorted(versions["t1"], key=lambda v: v["version"])
    assert v1["translations"]["hi"]["status"] == "pending"
    assert v2["translations"]["hi"]["status"] == "approved"
    assert v2["translations"]["mr"]["status"] == "pending"
    assert len(versions["t2"]) == 1

    audit = await translation_service.get_audit_trail("site1", TENANT, route="/h")
    approved_entries = [a for a in audit if a["action"] == "approved"]
    assert len(approved_entries) == 3  # t2/ta from the manual approve above + t1/hi + t1/mr from bulk


async def test_bulk_approve_pending_skips_rejected(translation_repo, translation_service):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    await translation_repo.upsert_source("site1", "/h", "t2", "en", "World")
    await translation_repo.save_translation("site1", "/h", "t2", "hi", "[hi] World", "P")
    t2 = next(d for d in await translation_repo.find_by_route("site1", "/h") if d["key"] == "t2")
    await translation_repo.reject_translation(str(t2["_id"]), "hi", "rev@example.com", "needs work")

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com")
    assert res == {"approved": 1, "skipped": 1, "failed": 0}

    docs = {d["key"]: d for d in await translation_repo.find_by_route("site1", "/h")}
    assert docs["t1"]["translations"]["hi"]["status"] == "approved"
    assert docs["t2"]["translations"]["hi"]["status"] == "rejected"


async def test_bulk_approve_pending_respects_lang_filter(translation_repo, translation_service):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    await translation_repo.save_translation("site1", "/h", "t1", "mr", "[mr] Hello", "P")

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com", lang="hi")
    assert res == {"approved": 1, "skipped": 0, "failed": 0}

    doc = (await translation_repo.find_by_route("site1", "/h"))[0]
    assert doc["translations"]["hi"]["status"] == "approved"
    assert doc["translations"]["mr"]["status"] == "pending"


async def test_bulk_approve_pending_respects_route_filter(translation_repo, translation_service):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    await translation_repo.upsert_source("site1", "/other", "t2", "en", "World")
    await translation_repo.save_translation("site1", "/other", "t2", "hi", "[hi] World", "P")

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com", route="/h")
    assert res == {"approved": 1, "skipped": 0, "failed": 0}

    other_doc = (await translation_repo.find_by_route("site1", "/other"))[0]
    assert other_doc["translations"]["hi"]["status"] == "pending"


async def test_bulk_approve_pending_raises_for_cross_tenant_site(translation_repo, translation_service):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")

    with pytest.raises(NotFoundError):
        await translation_service.bulk_approve_pending("site1", "other-tenant", "rev@example.com")

    doc = (await translation_repo.find_by_route("site1", "/h"))[0]
    assert doc["translations"]["hi"]["status"] == "pending"


async def test_bulk_approve_pending_handles_large_batch(translation_repo, translation_service):
    for i in range(150):
        key = f"t{i}"
        await translation_repo.upsert_source("site1", "/h", key, "en", f"Hello {i}")
        await translation_repo.save_translation("site1", "/h", key, "hi", f"[hi] Hello {i}", "P")

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com")
    assert res == {"approved": 150, "skipped": 0, "failed": 0}

    docs = await translation_repo.find_by_route("site1", "/h")
    assert all(d["translations"]["hi"]["status"] == "approved" for d in docs)

    audit = await translation_service.get_audit_trail("site1", TENANT, route="/h", limit=200)
    assert len([a for a in audit if a["action"] == "approved"]) == 150


async def test_bulk_approve_pending_surfaces_partial_write_failures(
    translation_repo, translation_service, monkeypatch
):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    await translation_repo.upsert_source("site1", "/h", "t2", "en", "World")
    await translation_repo.save_translation("site1", "/h", "t2", "hi", "[hi] World", "P")

    from pymongo.errors import BulkWriteError

    async def _boom(_ops):
        raise BulkWriteError({"writeErrors": [{"index": 0, "errmsg": "boom"}]})

    monkeypatch.setattr(translation_service._repo, "bulk_approve", _boom)

    res = await translation_service.bulk_approve_pending("site1", TENANT, "rev@example.com")
    assert res["failed"] == 1
    assert res["approved"] == 1
    assert res["skipped"] == 0


async def test_ensure_indexes_adds_covered_site_route_updated_at_index():
    client = AsyncMongoMockClient()
    db = client["test_seeds"]

    await TranslationRepository.ensure_indexes(db)

    keys = [info["key"] for info in (await db[TranslationRepository.COLLECTION].index_information()).values()]
    assert [("site_id", 1), ("route", 1), ("updated_at", 1)] in [list(k) for k in keys]
    await client.close()


async def test_list_routes_returns_each_route_once_sorted(translation_repo):
    await translation_repo.upsert_source("site1", "/a", "k1", "en", "Three")
    await translation_repo.upsert_source("site1", "/b", "k1", "en", "One")
    await translation_repo.upsert_source("site1", "/b", "k2", "en", "Two")
    await translation_repo.upsert_source("other", "/c", "k1", "en", "Four")

    assert await translation_repo.list_routes("site1") == ["/a", "/b"]
    assert await translation_repo.list_routes("empty") == []


async def test_list_routes_uses_distinct_with_max_time_ms(translation_repo, monkeypatch):
    seen = {}

    async def fake_distinct(key, filter=None, **kwargs):
        seen.update(key=key, filter=filter, **kwargs)
        return ["/b", "/a"]

    monkeypatch.setattr(translation_repo._col, "distinct", fake_distinct)

    assert await translation_repo.list_routes("site1") == ["/a", "/b"]
    assert seen == {"key": "route", "filter": {"site_id": "site1"}, "maxTimeMS": 30_000}


async def test_reject_translation_after_approval_flips_status_and_metadata(
    translation_repo, translation_service
):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    t1 = next(d for d in await translation_repo.find_by_route("site1", "/h") if d["key"] == "t1")
    translation_id = str(t1["_id"])

    await translation_service.approve_translation(translation_id, TENANT, "hi", "rev@example.com")
    approved_doc = await translation_repo.find_by_id(translation_id)
    assert approved_doc["translations"]["hi"]["status"] == "approved"

    await translation_service.reject_translation(
        translation_id, TENANT, "hi", "rev2@example.com", "changed my mind"
    )
    doc = await translation_repo.find_by_id(translation_id)

    entry = doc["translations"]["hi"]
    assert entry["status"] == "rejected"
    assert entry["rejected_by"] == "rev2@example.com"
    assert entry["rejection_reason"] == "changed my mind"
    assert entry["rejected_at"] is not None
    assert doc["status"] == "rejected"


async def test_approve_reject_cycle_is_fully_reversible_and_repeatable(
    translation_repo, translation_service
):
    await translation_repo.upsert_source("site1", "/h", "t1", "en", "Hello")
    await translation_repo.save_translation("site1", "/h", "t1", "hi", "[hi] Hello", "P")
    t1 = next(d for d in await translation_repo.find_by_route("site1", "/h") if d["key"] == "t1")
    translation_id = str(t1["_id"])

    async def status() -> str:
        doc = await translation_repo.find_by_id(translation_id)
        return doc["translations"]["hi"]["status"]

    await translation_service.approve_translation(translation_id, TENANT, "hi", "rev@example.com")
    assert await status() == "approved"

    await translation_service.reject_translation(translation_id, TENANT, "hi", "rev@example.com", "r1")
    assert await status() == "rejected"

    await translation_service.approve_translation(translation_id, TENANT, "hi", "rev@example.com")
    assert await status() == "approved"

    await translation_service.reject_translation(translation_id, TENANT, "hi", "rev@example.com", "r2")
    assert await status() == "rejected"

    await translation_service.approve_translation(translation_id, TENANT, "hi", "rev@example.com")
    assert await status() == "approved"


async def test_runtime_translate_reuses_existing_no_regenerate(
    translation_repo, translation_service, fake_provider
):
    await translation_service.extract_items("site1", [
        ExtractItem(key="t1", text="Hello", route="/h", source_lang="en"),
    ])
    await translation_service.runtime_translate("site1", "/h", "hi")
    assert len(fake_provider.calls) == 1
    await translation_service.runtime_translate("site1", "/h", "hi")
    assert len(fake_provider.calls) == 1


async def test_runtime_translate_falls_back_to_source_on_transient(
    translation_repo, translation_service, monkeypatch
):
    await translation_service.extract_items("site1", [
        ExtractItem(key="t1", text="Hi", route="/h", source_lang="en"),
    ])

    async def boom(*a, **k):
        raise TransientTranslationError("429")

    monkeypatch.setattr(translation_service._provider, "translate_batch", boom)
    monkeypatch.setattr(translation_service._provider, "translate", boom)

    result = await translation_service.runtime_translate("site1", "/h", "hi")
    assert result == {"t1": "Hi"}
    docs = await translation_repo.find_by_route("site1", "/h")
    assert docs[0].get("translations", {}) == {}


@pytest.fixture
async def bound_service(mock_db, fake_provider):
    await mock_db["websites"].insert_many(
        [{"site_id": "site1", "status": "Active", "domain": "acme.example", "languages": [{"code": "hi", "enabled": True}]}]
    )
    return TranslationService(mock_db, lambda: fake_provider, FakeRedis())


async def test_extract_items_stores_every_item_across_routes(bound_service):
    await bound_service.extract_items(
        "site1",
        [
            ExtractItem(key="t1", text="Hello", route="/a", source_lang="en"),
            ExtractItem(key="t2", text="World", route="/a"),
            ExtractItem(key="t1", text="Hello", route="/b"),
        ],
    )

    docs_a = await bound_service._repo.find_by_route("site1", "/a")
    docs_b = await bound_service._repo.find_by_route("site1", "/b")

    assert sorted((d["key"], d["source_text"], d["source_lang"]) for d in docs_a) == [
        ("t1", "Hello", "en"),
        ("t2", "World", "en"),
    ]
    assert [(d["key"], d["source_text"]) for d in docs_b] == [("t1", "Hello")]


async def test_extract_items_keeps_existing_docs_and_translations(bound_service):
    repo = bound_service._repo
    await repo.upsert_source("site1", "/a", "t1", "en", "Hello")
    await repo.save_translation("site1", "/a", "t1", "hi", "Namaste", "AzureTranslationProvider")

    await bound_service.extract_items(
        "site1",
        [
            ExtractItem(key="t1", text="Changed", route="/a"),
            ExtractItem(key="t2", text="World", route="/a"),
        ],
    )

    docs = {d["key"]: d for d in await repo.find_by_route("site1", "/a")}
    assert docs["t1"]["source_text"] == "Hello"
    assert docs["t1"]["translations"]["hi"]["text"] == "Namaste"
    assert docs["t2"]["source_text"] == "World"


async def test_extract_items_with_no_items_is_a_noop(bound_service):
    await bound_service.extract_items("site1", [])

    assert await bound_service._repo.find_by_route("site1", "/a") == []


async def test_extract_items_succeeds_with_no_origin_or_referer(bound_service):
    await bound_service.extract_items(
        "site1",
        [ExtractItem(key="t1", text="Hello", route="/home", source_lang="en")],
    )
    docs = await bound_service._repo.find_by_route("site1", "/home")
    assert [d["source_text"] for d in docs] == ["Hello"]


async def test_extract_items_still_requires_active_site(bound_service, mock_db):

    await mock_db["websites"].update_one({"site_id": "site1"}, {"$set": {"status": "Inactive"}})
    with pytest.raises(NotFoundError):
        await bound_service.extract_items(
            "site1",
            [ExtractItem(key="t1", text="Hello", route="/home", source_lang="en")],
        )


async def test_runtime_translate_rejects_unknown_lang(bound_service):
    from app.platform.error_handling import ValidationError

    await bound_service.extract_items(
        "site1",
        [ExtractItem(key="t1", text="Hello", route="/h", source_lang="en")],
    )
    with pytest.raises(ValidationError):
        await bound_service.runtime_translate("site1", "/h", "xx-not-a-lang")


async def test_lang_enabled_check_is_scoped_per_site(mock_db, fake_provider):
    await mock_db["websites"].insert_many(
        [
            {"site_id": "site_with_hi", "status": "Active", "languages": [{"code": "hi", "enabled": True}]},
            {"site_id": "site_without_hi", "status": "Active", "languages": [{"code": "bn", "enabled": True}]},
        ]
    )
    service = TranslationService(mock_db, lambda: fake_provider, FakeRedis())

    await service.extract_items(
        "site_with_hi", [ExtractItem(key="t1", text="Hello", route="/h", source_lang="en")]
    )
    await service.extract_items(
        "site_without_hi", [ExtractItem(key="t1", text="Hello", route="/h", source_lang="en")]
    )
    from app.platform.error_handling import ValidationError

    result = await service.runtime_translate("site_with_hi", "/h", "hi")
    assert result == {"t1": "Hello"}

    with pytest.raises(ValidationError):
        await service.runtime_translate("site_without_hi", "/h", "hi")


async def test_lang_present_but_not_enabled_is_rejected(mock_db, fake_provider):
    await mock_db["websites"].insert_many(
        [{"site_id": "site1", "status": "Active", "languages": [{"code": "hi", "enabled": False}]}]
    )
    service = TranslationService(mock_db, lambda: fake_provider, FakeRedis())

    await service.extract_items(
        "site1", [ExtractItem(key="t1", text="Hello", route="/h", source_lang="en")]
    )
    from app.platform.error_handling import ValidationError

    with pytest.raises(ValidationError):
        await service.runtime_translate("site1", "/h", "hi")


async def test_generate_for_review_translation_memory_reuse_still_auto_approves(
    translation_repo, translation_service, fake_provider
):
    id1 = await _seeded_translation_id(translation_repo, translation_service)
    await translation_service.generate_for_review("site1", TENANT, "/home", "hi")
    await translation_service.approve_translation(id1, TENANT, "hi", "reviewer@example.com")
    assert len(fake_provider.calls) == 1

    await translation_service.extract_items(
        "site1", [ExtractItem(key="t2", text="Hello", route="/about", source_lang="en")]
    )
    result = await translation_service.generate_for_review("site1", TENANT, "/about", "hi")

    assert result == {"t2": "[hi] Hello"}
    assert len(fake_provider.calls) == 1

    doc = (await translation_repo.find_by_route("site1", "/about"))[0]
    assert doc["translations"]["hi"]["provider"] == "TranslationMemory"
    assert doc["status"] == "approved"


def test_score_translation_is_bounded_and_penalises_dropped_placeholder():
    from app.services.quality_scorer import score_translation

    pmap = {"__PH0__": "<b>"}
    survived = score_translation("Hi __PH0__", "Bonjour __PH0__", pmap)
    dropped = score_translation("Hi __PH0__", "Bonjour", pmap)

    assert 0.0 <= dropped <= survived <= 1.0
    assert dropped < survived
    assert score_translation("anything", "", {}) == 0.0


def test_is_low_confidence_default_and_custom_threshold():
    from app.services.quality_scorer import is_low_confidence

    assert is_low_confidence(0.5) is True
    assert is_low_confidence(0.9) is False
    assert is_low_confidence(0.8, threshold=0.85) is True
    assert is_low_confidence(0.8, threshold=0.75) is False


def test_translation_response_exposes_low_confidence_flag():
    from app.models.responses.translation import TranslationResponse

    doc = {
        "_id": "abc",
        "site_id": "s1",
        "route": "/",
        "key": "t1",
        "source_text": "Hello",
        "translations": {
            "hi": {"text": "x", "quality_score": 0.4},
            "ta": {"text": "y", "quality_score": 0.95},
        },
    }
    out = TranslationResponse.from_doc(doc)

    assert out.translations["hi"]["low_confidence"] is True
    assert out.translations["ta"]["low_confidence"] is False
    assert out.low_confidence is True


def test_translation_response_low_confidence_false_when_all_ok():
    from app.models.responses.translation import TranslationResponse

    doc = {
        "_id": "abc", "site_id": "s1", "route": "/", "key": "t1", "source_text": "Hi",
        "translations": {"hi": {"text": "x", "quality_score": 0.95}},
    }
    out = TranslationResponse.from_doc(doc)
    assert out.translations["hi"]["low_confidence"] is False
    assert out.low_confidence is False


async def test_list_translations_low_confidence_only_filters(translation_repo, translation_service):
    await translation_service.extract_items("s1", [
        ExtractItem(key="low", text="A", route="/r", source_lang="en"),
        ExtractItem(key="ok", text="B", route="/r", source_lang="en"),
    ])
    await translation_repo.save_translation("s1", "/r", "low", "hi", "x", "AI", quality_score=0.4)
    await translation_repo.save_translation("s1", "/r", "ok", "hi", "y", "AI", quality_score=0.95)

    flagged = await translation_service.list_translations("s1", route="/r", low_confidence_only=True)
    assert [d["key"] for d in flagged] == ["low"]

    everything = await translation_service.list_translations("s1", route="/r")
    assert {d["key"] for d in everything} == {"low", "ok"}


async def _seed_two_langs(translation_repo, translation_service):
    translation_id = await _seeded_translation_id(translation_repo, translation_service)
    await translation_service.get_or_translate("site1", "/home", "kn")
    await translation_service.get_or_translate("site1", "/home", "ml")
    return translation_id


def _all_translation_entries_have_status(doc: dict) -> bool:
    return all(
        isinstance(entry, dict) and "status" in entry
        for entry in (doc.get("translations") or {}).values()
    )


async def _extract(service, *items, route="/h"):
    await service.extract_items(
        "site1", [ExtractItem(key=k, text=t, route=route, source_lang="en") for k, t in items]
    )


async def _add_rule(service, kind, text, lang="", translation=""):
    return await service.add_rule(
        "site1", TENANT, {"kind": kind, "text": text, "lang": lang, "translation": translation}, "rev"
    )


async def test_excluded_text_never_reaches_the_provider_and_is_served_as_source(
    translation_service, fake_provider
):
    await _add_rule(translation_service, "exclusion", r"\frac{*}{*}")
    await _extract(translation_service, ("m", r"\frac{1}{2}"), ("t", "Hello"))

    result = await translation_service.runtime_translate("site1", "/h", "hi")

    assert result == {"m": r"\frac{1}{2}", "t": "Hello"}
    assert [call[0] for call in fake_provider.calls] == ["Hello"]


async def test_excluded_text_is_served_as_source_even_when_already_approved(
    translation_repo, translation_service
):
    await _extract(translation_service, ("t", "Hello"))
    await translation_repo.save_translation("site1", "/h", "t", "hi", "नमस्ते", "P", auto_approved=True)
    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"t": "नमस्ते"}

    rule = await _add_rule(translation_service, "exclusion", "Hello")
    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"t": "Hello"}

    await translation_service.delete_rule(str(rule["_id"]), TENANT, "rev")
    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"t": "नमस्ते"}


async def test_override_is_served_without_provider_call_or_row_entry(
    translation_repo, translation_service, fake_provider
):
    await _add_rule(translation_service, "override", "Dates", "hi", "तारीख")
    await _extract(translation_service, ("d", "Dates"))

    result = await translation_service.runtime_translate("site1", "/h", "hi")

    assert result == {"d": "तारीख"}
    assert fake_provider.calls == []
    assert (await translation_repo.find_by_route("site1", "/h"))[0]["translations"] == {}


async def test_pages_own_approved_translation_wins_over_an_override(
    translation_repo, translation_service
):
    await _add_rule(translation_service, "override", "Dates", "hi", "तारीख")
    await _extract(translation_service, ("d", "Dates"))
    await translation_repo.save_translation("site1", "/h", "d", "hi", "खजूर", "P", auto_approved=True)

    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"d": "खजूर"}


async def test_override_beats_a_pending_page_translation_and_other_languages_are_untouched(
    translation_repo, translation_service
):
    await _add_rule(translation_service, "override", "Dates", "hi", "तारीख")
    await _extract(translation_service, ("d", "Dates"))
    await translation_repo.save_translation("site1", "/h", "d", "hi", "खजूर", "P")

    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"d": "तारीख"}
    assert (await translation_service.runtime_translate("site1", "/h", "mr")) == {"d": "Dates"}


async def test_deleting_an_override_returns_the_row_to_per_page_review(
    translation_repo, translation_service
):
    rule = await _add_rule(translation_service, "override", "Dates", "hi", "तारीख")
    await _extract(translation_service, ("d", "Dates"))
    assert (await translation_service.runtime_translate("site1", "/h", "hi")) == {"d": "तारीख"}

    await translation_service.delete_rule(str(rule["_id"]), TENANT, "rev")
    result = await translation_service.runtime_translate("site1", "/h", "hi")

    assert result == {"d": "Dates"}
    assert (await translation_repo.find_by_route("site1", "/h"))[0]["translations"]["hi"]["status"] == "pending"


async def test_get_or_translate_never_sends_excluded_text_to_the_provider(
    translation_service, fake_provider
):
    await _add_rule(translation_service, "exclusion", "Hello")
    await _add_rule(translation_service, "override", "Dates", "hi", "तारीख")
    await _extract(translation_service, ("a", "Hello"), ("b", "Dates"), ("c", "World"))

    result = await translation_service.get_or_translate("site1", "/h", "hi")

    assert result["a"] == "Hello"
    assert result["b"] == "तारीख"
    assert [call[0] for call in fake_provider.calls] == ["World"]


def test_only_translation_repository_and_migration_021_write_translations_collection():
    import pathlib
    import re

    platform_root = pathlib.Path(__file__).resolve().parents[2]
    app_root = platform_root / "app"
    allowed = {app_root / "repositories" / "translation_repository.py"}

    pattern = re.compile(r'db\[\s*["\']translations["\']\s*\]|db\.translations\b')
    offenders = []
    for path in app_root.rglob("*.py"):
        if path in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        if pattern.search(text):
            offenders.append(str(path.relative_to(platform_root)))

    assert offenders == [], (
        f"Found code outside TranslationRepository writing the translations "
        f"collection directly: {offenders}"
    )


def test_extract_request_skips_oversized_item_and_keeps_the_rest():
    body = ExtractRequest(
        site_id="site1",
        items=[
            {"key": "t1", "text": "kept one", "route": "/a"},
            {"key": "t2", "text": "x" * 5001, "route": "/a"},
            {"key": "t3", "text": "y" * 5000, "route": "/a"},
        ],
    )

    assert [item.key for item in body.items] == ["t1", "t3"]


@pytest.mark.parametrize("items", [[], [{"key": "t2", "text": "x" * 5001, "route": "/a"}]])
def test_extract_request_rejects_when_no_item_is_left(items):
    with pytest.raises(ValueError, match="at least 1 item|Items must not be empty"):
        ExtractRequest(site_id="site1", items=items)


def test_extract_request_logs_each_skipped_item(caplog):
    with caplog.at_level("WARNING"):
        ExtractRequest(
            site_id="site1",
            items=[{"key": "t2", "text": "x" * 5001, "route": "/a"}, {"key": "t1", "text": "kept", "route": "/a"}],
        )

    assert caplog.records[0].getMessage() == "extract skipped oversized item site=site1 route=/a key=t2 length=5001"




async def test_runtime_serving_applies_a_rule_regardless_of_how_many_rules_the_site_has(
    monkeypatch, mock_db, translation_service, fake_provider
):
    from app.repositories import translation_rule_repository

    monkeypatch.setattr(translation_rule_repository, "MAX_RULES", 3)
    await mock_db["translation_rules"].insert_many(
        [
            {"site_id": "site1", "kind": "override", "text": f"Filler {i}", "lang": "hi", "translation": f"f{i}"}
            for i in range(10)
        ]
    )
    await _add_rule(translation_service, "override", "Exercise Reading", "hi", "अभ्यास पठन")
    await _extract(translation_service, ("e", "Exercise Reading"))

    served = await translation_service.runtime_translate("site1", "/h", "hi")
    assert served == {"e": "अभ्यास पठन"}
    assert fake_provider.calls == []

    capped = await translation_service._rules("site1")
    assert "Exercise Reading" not in {t for _, t in capped.override_literals}


async def test_runtime_serving_still_applies_exclusions_and_wildcard_rules_past_the_find_by_site_cap(
    monkeypatch, mock_db, translation_service, fake_provider
):
    from app.repositories import translation_rule_repository

    monkeypatch.setattr(translation_rule_repository, "MAX_RULES", 3)
    await mock_db["translation_rules"].insert_many(
        [
            {"site_id": "site1", "kind": "override", "text": f"Filler {i}", "lang": "hi", "translation": f"f{i}"}
            for i in range(10)
        ]
    )
    await _add_rule(translation_service, "exclusion", "me@example.org")
    await _add_rule(translation_service, "override", "Grade ?", "hi", "कक्षा")
    await _extract(translation_service, ("m", "me@example.org"), ("g", "Grade 5"))

    served = await translation_service.runtime_translate("site1", "/h", "hi")

    assert served == {"m": "me@example.org", "g": "कक्षा"}
    assert fake_provider.calls == []


async def test_find_for_texts_returns_only_matching_literals_plus_exclusions_and_wildcards(
    mock_db, translation_service
):
    from app.repositories.translation_rule_repository import TranslationRuleRepository

    await _add_rule(translation_service, "override", "A", "hi", "a")
    await _add_rule(translation_service, "override", "B", "hi", "b")
    await _add_rule(translation_service, "override", "Grade ?", "hi", "g")
    await _add_rule(translation_service, "exclusion", "X")
    await mock_db["translation_rules"].insert_one(
        {"site_id": "site2", "kind": "override", "text": "A", "lang": "hi", "translation": "other-site"}
    )

    rules = await TranslationRuleRepository(mock_db).find_for_texts("site1", ["A"])

    assert sorted((r["kind"], r["text"]) for r in rules) == [
        ("exclusion", "X"),
        ("override", "A"),
        ("override", "Grade ?"),
    ]


async def test_loading_all_rules_warns_with_the_count_when_the_load_cap_is_reached(
    monkeypatch, caplog, mock_db, translation_service
):
    monkeypatch.setattr("app.repositories.translation_rule_repository.MAX_RULES", 2)
    caplog.set_level("WARNING", logger="app.repositories.translation_rule_repository")
    rules = mock_db["translation_rules"]
    repo = translation_service._rule_repo

    await rules.insert_one({"site_id": "site1", "kind": "override", "text": "T0", "lang": "hi", "translation": "x"})
    await repo.find_by_site("site1")
    assert not [r for r in caplog.records if "MAX_RULES" in r.getMessage()]

    await rules.insert_many(
        [{"site_id": "site1", "kind": "override", "text": f"T{i}", "lang": "hi", "translation": "x"} for i in (1, 2, 3)]
    )
    await repo.find_by_site("site1")
    warned = [r for r in caplog.records if "MAX_RULES" in r.getMessage()]
    assert len(warned) == 1
    assert warned[0].rule_count == 2
    assert warned[0].max_rules == 2
    assert warned[0].site_id == "site1"
    assert "2 rules for site site1" in warned[0].getMessage()


@pytest.mark.parametrize("path", ["runtime_translate", "get_or_translate"])
async def test_translation_memory_uses_one_lookup_per_route(
    translation_repo, translation_service, fake_provider, monkeypatch, path
):
    await _extract(translation_service, *[(f"k{i}", f"Text {i}") for i in range(20)])
    await _extract(translation_service, ("a", "Text 0"), ("b", "Text 1"), route="/approved")
    await translation_repo.save_translation("site1", "/approved", "a", "hi", "memory", "P", auto_approved=True)
    await translation_repo.save_translation("site1", "/approved", "b", "hi", "not approved", "P")
    lookups = []
    original = translation_service._repo.find_exact_matches

    async def counted(site_id, docs, lang, batch_size):
        lookups.append((len(docs), batch_size))
        return await original(site_id, docs, lang, batch_size)

    monkeypatch.setattr(translation_service._repo, "find_exact_matches", counted)

    await getattr(translation_service, path)("site1", "/h", "hi")

    assert lookups == [(20, 200)]
    served = {d["key"]: d["translations"]["hi"] for d in await translation_repo.find_by_route("site1", "/h")}
    assert (served["k0"]["text"], served["k0"]["provider"]) == ("memory", "TranslationMemory")
    assert served["k1"]["text"] == "[hi] Text 1"
    assert "Text 0" not in fake_provider.calls


async def test_find_exact_matches_is_scoped_to_site_and_source_language(translation_repo):
    for site, key, source_lang in (("site1", "en", "en"), ("site1", "fr", "fr"), ("other", "en", "en")):
        await translation_repo.upsert_source(site, "/x", key, source_lang, "Chat")
        await translation_repo.save_translation(site, "/x", key, "hi", f"{site}-{source_lang}", "P", auto_approved=True)

    matches = await translation_repo.find_exact_matches("site1", [{"source_text": "Chat", "source_lang": "en"}], "hi", 200)

    assert matches == {("en", "Chat"): "site1-en"}
    assert await translation_repo.find_exact_matches("site1", [], "hi", 200) == {}


async def test_find_exact_matches_queries_in_batches(translation_repo, monkeypatch):
    docs = [{"source_text": f"Text {i}", "source_lang": "en"} for i in range(12)]
    for i, doc in enumerate(docs):
        await translation_repo.upsert_source("site1", "/x", f"k{i}", "en", doc["source_text"])
        await translation_repo.save_translation("site1", "/x", f"k{i}", "hi", f"hi {i}", "P", auto_approved=True)
    sizes = []
    original = translation_repo._col.aggregate

    async def counted(pipeline, *args, **kwargs):
        sizes.append(len(pipeline[0]["$match"]["source_text"]["$in"]))
        return await original(pipeline, *args, **kwargs)

    monkeypatch.setattr(translation_repo._col, "aggregate", counted)

    matches = await translation_repo.find_exact_matches("site1", docs, "hi", 5)

    assert sizes == [5, 5, 2]
    assert matches == {("en", f"Text {i}"): f"hi {i}" for i in range(12)}
