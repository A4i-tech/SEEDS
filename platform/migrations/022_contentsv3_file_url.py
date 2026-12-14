#!/usr/bin/env python3
"""Migration 022 — contentsV3: backfill file_url from the first processed audio item.

Device push reads only file_url. Content processed before file_url existed has
the audio link in audio_content[0].audio_url and an empty file_url.

Idempotent: only touches processed items whose file_url is missing or empty.

Usage:
    python migrations/migrate.py --only 022 [--dry-run] [--mongo-uri URI]
"""
from __future__ import annotations

from pymongo import AsyncMongoClient

_NEEDS_FILE_URL = {
    "is_processed": True,
    "$or": [{"file_url": {"$exists": False}}, {"file_url": ""}],
    "audio_content.0.audio_url": {"$exists": True, "$ne": ""},
}


async def migrate(mongo_uri: str, dry_run: bool) -> None:
    client: AsyncMongoClient = AsyncMongoClient(mongo_uri)  # type: ignore[type-arg]
    try:
        contents = client.get_default_database()["contentsV3"]
        print(f"contentsV3: {await contents.count_documents(_NEEDS_FILE_URL)} items need file_url")
        if not dry_run:
            result = await contents.update_many(
                _NEEDS_FILE_URL,
                [{"$set": {"file_url": {"$arrayElemAt": ["$audio_content.audio_url", 0]}}}],
            )
            print(f"  Updated: {result.modified_count}")
    finally:
        await client.close()
