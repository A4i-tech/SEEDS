from __future__ import annotations

import importlib.util
import os
from datetime import UTC, datetime

import pytest

from app.repositories.translation_repository import TranslationRepository
from tests.support.mongomock_async import AsyncMongoMockClient

pytestmark = pytest.mark.asyncio

MIGRATION = os.path.join(os.path.dirname(__file__), "..", "..", "migrations", "023_translation_routes.py")


@pytest.fixture
async def db():
    client = AsyncMongoMockClient()
    database = client["seeds_test"]
    await TranslationRepository.ensure_indexes(database)
    yield database
    await client.close()


async def _route_times(db, site="s1"):
    docs = await db["translation_routes"].find({"site_id": site}).to_list(length=None)
    return {d["route"]: d["updated_at"] for d in docs}


async def _age_routes(db, *routes):
    for offset, route in enumerate(routes):
        await db["translation_routes"].update_one(
            {"route": route}, {"$set": {"updated_at": datetime(2020, 1, 1 + offset, tzinfo=UTC)}}
        )


async def _translation_id(db, route, key):
    return str((await db["translations"].find_one({"route": route, "key": key}))["_id"])


async def test_upsert_source_records_the_route_once(db):
    repo = TranslationRepository(db)
    await repo.upsert_source("s1", "/a", "k1", "en", "One")
    first = (await _route_times(db))["/a"]

    await repo.upsert_source("s1", "/a", "k1", "en", "One")

    assert await db["translation_routes"].count_documents({}) == 1
    assert (await _route_times(db))["/a"] == first


async def test_save_translation_bumps_the_route(db):
    repo = TranslationRepository(db)
    await repo.upsert_source("s1", "/a", "k1", "en", "One")
    await repo.upsert_source("s1", "/b", "k1", "en", "Two")
    await _age_routes(db, "/a", "/b")
    assert await repo.list_routes("s1") == ["/b", "/a"]

    await repo.save_translation("s1", "/a", "k1", "hi", "x", "P")

    assert await repo.list_routes("s1") == ["/a", "/b"]


@pytest.mark.parametrize("action", ["update_text", "approve", "reject"])
async def test_by_id_writes_bump_the_route(db, action):
    repo = TranslationRepository(db)
    await repo.upsert_source("s1", "/a", "k1", "en", "One")
    await repo.upsert_source("s1", "/b", "k1", "en", "Two")
    await repo.save_translation("s1", "/a", "k1", "hi", "x", "P")
    await repo.save_translation("s1", "/b", "k1", "hi", "y", "P")
    await _age_routes(db, "/a", "/b")
    assert await repo.list_routes("s1") == ["/b", "/a"]
    tid = await _translation_id(db, "/a", "k1")

    if action == "update_text":
        await repo.update_translation_text(tid, "hi", "z")
    elif action == "approve":
        await repo.approve_translation(tid, "hi", "u1", 1)
    else:
        await repo.reject_translation(tid, "hi", "u1", "bad")

    assert await repo.list_routes("s1") == ["/a", "/b"]


async def test_by_id_write_on_missing_translation_creates_no_route(db):
    repo = TranslationRepository(db)

    await repo.update_translation_text("0" * 24, "hi", "z")

    assert await db["translation_routes"].count_documents({}) == 0


async def test_bulk_approve_bumps_the_routes(db):
    from pymongo import UpdateOne

    repo = TranslationRepository(db)
    await repo.upsert_source("s1", "/a", "k1", "en", "One")
    await repo.upsert_source("s1", "/b", "k1", "en", "Two")
    await _age_routes(db, "/a", "/b")
    later = datetime(2100, 1, 1, tzinfo=UTC)
    tid = (await db["translations"].find_one({"route": "/a"}))["_id"]

    await repo.bulk_approve([UpdateOne({"_id": tid}, {"$set": {"updated_at": later}})], {("s1", "/a")}, later)

    assert await repo.list_routes("s1") == ["/a", "/b"]


async def test_list_routes_is_scoped_to_the_site_and_ties_break_by_route(db):
    repo = TranslationRepository(db)
    await repo.upsert_source("s1", "/b", "k1", "en", "One")
    await repo.upsert_source("other", "/c", "k1", "en", "Two")
    same = datetime(2100, 1, 1, tzinfo=UTC)
    await db["translation_routes"].update_many({}, {"$set": {"updated_at": same}})
    await repo.upsert_source("s1", "/a", "k1", "en", "Three")
    await db["translation_routes"].update_many({}, {"$set": {"updated_at": same}})

    assert await repo.list_routes("s1") == ["/a", "/b"]


async def test_migration_backfills_the_latest_update_per_route(db):
    spec = importlib.util.spec_from_file_location("m023", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    old, new = datetime(2026, 1, 1), datetime(2026, 6, 1)
    await db["translations"].insert_many(
        [
            {"site_id": "s1", "route": "/a", "key": "k1", "updated_at": old},
            {"site_id": "s1", "route": "/a", "key": "k2", "updated_at": new},
            {"site_id": "s1", "route": "/b", "key": "k1", "updated_at": old},
            {"site_id": "s2", "route": "/a", "key": "k1", "updated_at": old},
        ]
    )

    result = await module.run(db, dry_run=False)

    assert result == {"routes": 3, "stored": 3}
    assert await _route_times(db) == {"/a": new, "/b": old}
    assert await _route_times(db, "s2") == {"/a": old}

    again = await module.run(db, dry_run=False)
    assert again == {"routes": 3, "stored": 3}
    assert await db["translation_routes"].count_documents({}) == 3


async def test_migration_dry_run_writes_nothing(db):
    spec = importlib.util.spec_from_file_location("m023", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    await db["translations"].insert_one({"site_id": "s1", "route": "/a", "key": "k1", "updated_at": datetime(2026, 1, 1)})

    result = await module.run(db, dry_run=True)

    assert result == {"routes": 1, "stored": 0}
    assert await db["translation_routes"].count_documents({}) == 0
