from __future__ import annotations

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.models.requests.translation_requests import ExtractItem
from app.providers.translation_provider import TransientTranslationError, TranslationProvider
from app.repositories.translation_repository import TranslationRepository
from app.services.translation_service import TranslationService
from tests.support.fake_redis import FakeRedis
from tests.support.mongomock_async import AsyncMongoMockClient

TENANT = "tenant-1"


class _Provider(TranslationProvider):
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail = False

    async def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if self.fail:
            raise TransientTranslationError("down")
        self.calls.append(text)
        return f"[{target_lang}] {text}"


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture
def provider():
    return _Provider()


@pytest.fixture
def redis():
    return FakeRedis()


@pytest.fixture
async def service(mock_db, provider, redis):
    await mock_db["websites"].insert_many(
        [{"site_id": "site1", "status": "Active", "tenant_id": TENANT, "languages": [{"code": "hi"}, {"code": "mr"}]}]
    )
    return TranslationService(mock_db, lambda: provider, redis, enforce_lang_validation=False)


@pytest.fixture
def repo(mock_db):
    return TranslationRepository(mock_db)


class _Spy:
    """Counts how often the database is read to serve a route."""

    def __init__(self, repo: TranslationRepository) -> None:
        self.reads = 0
        original = repo.find_by_route

        async def counted(site_id, route):
            self.reads += 1
            return await original(site_id, route)

        repo.find_by_route = counted


@pytest.fixture
def spy(service):
    return _Spy(service._repo)


async def _extract(service, route, *pairs):
    await service.extract_items(
        "site1", [ExtractItem(key=k, text=t, route=route) for k, t in pairs]
    )


async def _warm(service, route, lang="hi"):
    await service.runtime_translate("site1", route, lang)
    await service.runtime_translate("site1", route, lang)


async def _rule(service, kind, text, lang="", translation=""):
    return await service.add_rule(
        "site1", TENANT, {"kind": kind, "text": text, "lang": lang, "translation": translation}, "rev"
    )


async def test_second_request_for_the_same_url_is_served_from_the_cache(service, spy):
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/h", ("d", "Dates"))

    assert await service.runtime_translate("site1", "/h", "hi") == {"d": "तारीख"}
    reads = spy.reads
    assert await service.runtime_translate("site1", "/h", "hi") == {"d": "तारीख"}
    assert spy.reads == reads


async def test_cache_is_per_url_and_per_language(service, spy):
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))
    await _extract(service, "/b", ("d", "Dates"))

    await service.runtime_translate("site1", "/a", "hi")
    reads = spy.reads
    await service.runtime_translate("site1", "/b", "hi")
    await service.runtime_translate("site1", "/a", "mr")
    assert spy.reads == reads + 2


async def test_new_entry_for_the_page_clears_that_page_only(service, spy):
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))
    await _extract(service, "/b", ("d", "Dates"))
    await _warm(service, "/a")
    await _warm(service, "/b")

    await _extract(service, "/a", ("d", "Dates"), ("n", "New text"))
    reads = spy.reads
    served = await service.runtime_translate("site1", "/a", "hi")
    assert spy.reads == reads + 1
    assert served["d"] == "तारीख"
    assert "n" in served
    await service.runtime_translate("site1", "/b", "hi")
    assert spy.reads == reads + 1


async def test_re_extracting_known_text_does_not_clear_the_cache(service, spy):
    await _extract(service, "/a", ("d", "Dates"))
    await _warm(service, "/a")
    reads = spy.reads

    await _extract(service, "/a", ("d", "Dates"))
    await service.runtime_translate("site1", "/a", "hi")

    assert spy.reads == reads


@pytest.mark.parametrize("kind,text,lang,translation", [("override", "Other", "hi", "x"), ("exclusion", "Dates", "", "")])
async def test_adding_a_site_rule_clears_every_page_of_the_site(service, spy, kind, text, lang, translation):
    await _extract(service, "/a", ("d", "Dates"))
    await _extract(service, "/b", ("d", "Dates"))
    await _warm(service, "/a")
    await _warm(service, "/b")
    reads = spy.reads

    await _rule(service, kind, text, lang, translation)
    await service.runtime_translate("site1", "/a", "hi")
    await service.runtime_translate("site1", "/b", "hi")

    assert spy.reads == reads + 2


async def test_exclusion_added_after_caching_is_served_at_once(service):
    await _extract(service, "/a", ("d", "Dates"))
    await _warm(service, "/a")

    await _rule(service, "exclusion", "Dates")

    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Dates"}


async def test_updating_and_deleting_a_site_rule_clear_the_cache(service):
    rule = await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "तारीख"}

    await service.update_rule(
        str(rule["_id"]), TENANT, {"kind": "override", "text": "Dates", "lang": "hi", "translation": "दिनांक"}, "rev"
    )
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "दिनांक"}

    await service.delete_rule(str(rule["_id"]), TENANT, "rev")
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Dates"}


async def test_editing_or_approving_a_translation_clears_that_page(service, repo):
    await _extract(service, "/a", ("d", "Dates"))
    await repo.save_translation("site1", "/a", "d", "hi", "पुराना", "P", auto_approved=True)
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "पुराना"}
    doc = (await repo.find_by_route("site1", "/a"))[0]

    await service.update_translation(str(doc["_id"]), TENANT, "hi", "नया", "rev")
    await service.approve_translation(str(doc["_id"]), TENANT, "hi", "rev")

    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "नया"}


async def test_approving_one_language_keeps_the_other_cached(service, repo, spy):
    await _extract(service, "/a", ("d", "Dates"))
    for lang in ("hi", "mr"):
        await repo.save_translation("site1", "/a", "d", lang, lang, "P", auto_approved=True)
        await service.runtime_translate("site1", "/a", lang)
    doc = (await repo.find_by_route("site1", "/a"))[0]
    reads = spy.reads

    await service.approve_translation(str(doc["_id"]), TENANT, "hi", "rev")
    await service.runtime_translate("site1", "/a", "mr")
    assert spy.reads == reads
    await service.runtime_translate("site1", "/a", "hi")
    assert spy.reads == reads + 1


async def test_a_response_with_a_failed_translation_is_not_cached(service, provider, spy):
    await _extract(service, "/a", ("d", "Hello"))
    provider.fail = True
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Hello"}
    reads = spy.reads

    provider.fail = False
    await service.runtime_translate("site1", "/a", "hi")

    assert spy.reads == reads + 1
    assert provider.calls == ["Hello"]


async def test_responses_are_stored_with_the_ttl(service, redis):
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))

    await service.runtime_translate("site1", "/a", "hi")

    assert list(redis.ttls.values()) == [172800]


async def test_a_response_that_had_to_translate_is_not_cached(service, redis):
    await _extract(service, "/a", ("d", "Dates"))

    await service.runtime_translate("site1", "/a", "hi")
    assert redis.data == {}

    await service.runtime_translate("site1", "/a", "hi")
    assert list(redis.data) == ["trc:site1:hi:/a"]


async def test_an_empty_response_is_not_cached(service, redis):
    assert await service.runtime_translate("site1", "/unknown", "hi") == {}
    assert redis.data == {}


async def test_redis_down_serves_from_the_database(service, redis, provider):
    await _extract(service, "/a", ("d", "Hello"))
    redis.down = True

    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Hello"}
    assert provider.calls == ["Hello"]


async def test_redis_down_fails_a_write(service, redis):
    redis.down = True

    with pytest.raises(RedisConnectionError):
        await _extract(service, "/a", ("d", "Hello"))


async def test_bulk_approve_clears_only_pages_with_an_approval(service, redis, repo):
    await _extract(service, "/a", ("d", "Hello"))
    await _extract(service, "/b", ("d", "Bye"))
    await repo.save_translation("site1", "/a", "d", "hi", "pending", "P")
    await repo.save_translation("site1", "/b", "d", "hi", "done", "P", auto_approved=True)
    await service.runtime_translate("site1", "/a", "hi")
    await service.runtime_translate("site1", "/b", "hi")

    await service.bulk_approve_pending("site1", TENANT, "rev")

    assert list(redis.data) == ["trc:site1:hi:/b"]


def test_ttl_defaults_to_two_days_and_must_be_positive(monkeypatch):
    from app.platform.settings import Settings

    assert Settings().translation_cache_ttl_seconds == 172800
    monkeypatch.setenv("TRANSLATION_CACHE_TTL_SECONDS", "0")
    with pytest.raises(ValueError):
        Settings()


def test_redis_url_is_required(monkeypatch):
    from app.platform.settings import Settings

    monkeypatch.setenv("REDIS_URL", "")
    with pytest.raises(ValueError, match="REDIS_URL is empty"):
        Settings()
