from __future__ import annotations

import pytest

from app.providers.translation_provider import TransientTranslationError, TranslationProvider
from app.repositories.translation_repository import TranslationRepository
from app.services import route_cache as rc
from app.services.route_cache import MemoryBackend, RouteCache
from app.services.translation_service import TranslationService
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


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture
def provider():
    return _Provider()


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def cache(clock):
    return RouteCache(MemoryBackend(clock=clock), ttl_seconds=172800)


@pytest.fixture
async def service(mock_db, provider, cache):
    await mock_db["websites"].insert_many([{"site_id": "site1", "status": "Active", "tenant_id": TENANT}])
    return TranslationService(mock_db, lambda: provider, enforce_lang_validation=False, route_cache=cache)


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
        "site1", [{"key": k, "text": t, "route": route, "source_lang": "en"} for k, t in pairs]
    )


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
    await service.runtime_translate("site1", "/a", "hi")
    await service.runtime_translate("site1", "/b", "hi")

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
    await service.runtime_translate("site1", "/a", "hi")  # generates a pending entry, which clears the page
    await service.runtime_translate("site1", "/a", "hi")  # now cached
    reads = spy.reads

    await _extract(service, "/a", ("d", "Dates"))
    await service.runtime_translate("site1", "/a", "hi")

    assert spy.reads == reads


@pytest.mark.parametrize("kind,text,lang,translation", [("override", "Other", "hi", "x"), ("exclusion", "Dates", "", "")])
async def test_adding_a_site_rule_clears_every_page_of_the_site(service, spy, kind, text, lang, translation):
    await _extract(service, "/a", ("d", "Dates"))
    await _extract(service, "/b", ("d", "Dates"))
    await service.runtime_translate("site1", "/a", "hi")
    await service.runtime_translate("site1", "/b", "hi")
    reads = spy.reads

    await _rule(service, kind, text, lang, translation)
    await service.runtime_translate("site1", "/a", "hi")
    await service.runtime_translate("site1", "/b", "hi")

    assert spy.reads == reads + 2


async def test_exclusion_added_after_caching_is_served_at_once(service):
    await _extract(service, "/a", ("d", "Dates"))
    await service.runtime_translate("site1", "/a", "hi")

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


async def test_a_response_with_a_failed_translation_is_not_cached(service, provider, spy):
    await _extract(service, "/a", ("d", "Hello"))
    provider.fail = True
    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Hello"}
    reads = spy.reads

    provider.fail = False
    await service.runtime_translate("site1", "/a", "hi")

    assert spy.reads == reads + 1
    assert provider.calls == ["Hello"]


async def test_entries_expire_after_the_ttl(service, spy, clock):
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))
    await service.runtime_translate("site1", "/a", "hi")
    reads = spy.reads

    clock.now = 172800 - 1
    await service.runtime_translate("site1", "/a", "hi")
    assert spy.reads == reads

    clock.now = 172800 + 1
    await service.runtime_translate("site1", "/a", "hi")
    assert spy.reads == reads + 1


async def test_a_failing_backend_falls_through_to_the_database(mock_db, provider):
    class Broken:
        async def get(self, key):
            raise ConnectionError

        async def mget(self, keys):
            raise ConnectionError

        async def setex(self, key, ttl, value):
            raise ConnectionError

        async def incr(self, key):
            raise ConnectionError

    await mock_db["websites"].insert_many([{"site_id": "site1", "status": "Active", "tenant_id": TENANT}])
    service = TranslationService(
        mock_db, lambda: provider, enforce_lang_validation=False, route_cache=RouteCache(Broken(), 60)
    )
    await _rule(service, "override", "Dates", "hi", "तारीख")
    await _extract(service, "/a", ("d", "Dates"))

    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "तारीख"}


async def test_service_without_a_cache_behaves_as_before(mock_db, provider):
    await mock_db["websites"].insert_many([{"site_id": "site1", "status": "Active", "tenant_id": TENANT}])
    service = TranslationService(mock_db, lambda: provider, enforce_lang_validation=False)
    await _extract(service, "/a", ("d", "Hello"))

    assert await service.runtime_translate("site1", "/a", "hi") == {"d": "Hello"}


def test_ttl_defaults_to_two_days_and_zero_disables_the_cache(monkeypatch):
    from app.platform.settings import get_settings

    assert get_settings().translation_cache_ttl_seconds == 172800

    class _S:
        translation_cache_ttl_seconds = 0
        redis_url = ""

    monkeypatch.setattr(rc, "_cache", None)
    monkeypatch.setattr(rc, "_cache_built", False)
    monkeypatch.setattr("app.platform.settings.get_settings", lambda: _S())
    assert rc.get_route_cache() is None
