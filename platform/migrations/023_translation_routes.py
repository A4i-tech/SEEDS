from __future__ import annotations

from datetime import datetime
from typing import Any

READ_BATCH = 2000


async def _latest_update_per_route(col: Any) -> dict[tuple[str, str], datetime]:
    latest: dict[tuple[str, str], datetime] = {}
    last_id = None
    while True:
        query = {} if last_id is None else {"_id": {"$gt": last_id}}
        batch = (
            await col.find(query, {"site_id": 1, "route": 1, "updated_at": 1})
            .sort("_id", 1)
            .limit(READ_BATCH)
            .to_list(length=None)
        )
        if not batch:
            return latest
        for doc in batch:
            key = (doc["site_id"], doc["route"])
            if key not in latest or doc["updated_at"] > latest[key]:
                latest[key] = doc["updated_at"]
        last_id = batch[-1]["_id"]


async def run(db: Any, dry_run: bool) -> int:
    from app.repositories.translation_repository import TranslationRepository

    latest = await _latest_update_per_route(db[TranslationRepository.COLLECTION])
    print(f"{len(latest)} (site, route) pair(s) found in translations.")
    if dry_run:
        print("[DRY-RUN] translation_routes not written.")
        return len(latest)

    await TranslationRepository.ensure_indexes(db)
    await TranslationRepository(db).upsert_routes(latest)
    print(f"{len(latest)} route(s) written to translation_routes.")
    return len(latest)


async def migrate(mongo_uri: str, dry_run: bool) -> None:
    from pymongo import AsyncMongoClient

    from app.platform.database import _extract_db_name

    client: AsyncMongoClient = AsyncMongoClient(mongo_uri)  # type: ignore[type-arg]
    db_name = _extract_db_name(mongo_uri)
    print(f"Database: {db_name}")

    try:
        await run(client[db_name], dry_run)
    finally:
        await client.close()
    if not dry_run:
        print("Migration complete.")
