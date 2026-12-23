
from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.models.requests.content_requests import (
    ContentCreate,
    ContentCreateRequest,
    ContentUpdateRequest,
    QuizCreate,
    QuizCreateRequest,
)
from app.models.responses.content import AudioContent, QuizContent, WebsiteExtractResponse
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import NotFoundError
from app.providers.blob_storage import blob_url, get_blob_storage_provider, parse_blob_url
from app.repositories.content_job_repository import ContentJobRepository, ContentJobType
from app.repositories.content_repository import ContentRepository
from app.repositories.quiz_repository import QuizRepository
from app.services.website_extractor import WebsiteExtractor

logger = logging.getLogger(__name__)



def _sort_key(item: AudioContent | QuizContent) -> tuple:
    return (-(item.creation_time or 0), item.id)


async def _checked_files(file_url: str, audio_content: list[Any]) -> tuple[str, list[Any]]:
    audio_urls = [item.get("audio_url", "") for item in audio_content]
    if file_url and audio_urls and file_url != audio_urls[0]:
        raise ValueError("Send either file_url or audio_content, not both.")
    blob = get_blob_storage_provider()
    for url in {file_url, *audio_urls} - {""}:
        await blob.check_upload(url)
    if file_url.lower().endswith(".mp3") and not audio_content:
        audio_content = [{"audio_url": file_url}]
    return file_url or next(iter(audio_urls), ""), audio_content


def _merge_sorted(
    contents: list[dict[str, Any]], quizzes: list[dict[str, Any]]
) -> list[AudioContent | QuizContent]:
    items: list[AudioContent | QuizContent] = [AudioContent.from_doc(d) for d in contents]
    items += [QuizContent.from_doc(d) for d in quizzes]
    items.sort(key=_sort_key)
    return items


class ContentService:
    def __init__(self, db: AsyncDatabase) -> None:
        self._content_repo = ContentRepository(db)
        self._quiz_repo = QuizRepository(db)
        self._job_repo = ContentJobRepository(db)
        self._website_extractor = WebsiteExtractor()

    async def enqueue_content_job(self, content_id: str) -> str:
        return await self._job_repo.create(content_id, ContentJobType.CONTENT)

    async def enqueue_quiz_job(self, quiz_id: str) -> str:
        return await self._job_repo.create(quiz_id, ContentJobType.QUIZ)

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        return await self._job_repo.find_by_id(job_id)

    async def list_active_jobs(self) -> list[dict[str, Any]]:
        return await self._job_repo.find_active()


    async def get_themes(
        self,
        tenant_id: str,
        language: str,
        school_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return await self._content_repo.find_themes(tenant_id, language, school_id)

    async def list_content(
        self,
        tenant_id: str,
        school_id: str | None,
        language: str | None,
        theme: str | None,
        exp_name: str | None,
        cursor: str | None,
        limit: int,
    ) -> list[AudioContent | QuizContent]:
        """Return merged, sorted results of length up to limit+1.

        Callers use len > limit to determine hasMore and slice to limit.
        """
        after_ct = _parse_cursor(cursor)
        fetch_limit = limit + 1

        fetch_content = not (exp_name and exp_name.lower() == "quiz")
        fetch_quizzes = not (exp_name and exp_name.lower() not in (None, "quiz"))

        if language and theme and exp_name:
            if exp_name.lower() == "quiz":
                fetch_content = False
            else:
                fetch_quizzes = False

        contents = (
            await self._content_repo.list_paginated(
                tenant_id, school_id, language, theme, exp_name,
                after_ct, fetch_limit,
            )
            if fetch_content else []
        )
        quizzes = (
            await self._quiz_repo.list_paginated(
                tenant_id, school_id, language, theme, exp_name,
                after_ct, fetch_limit,
            )
            if fetch_quizzes else []
        )
        return _merge_sorted(contents, quizzes)

    async def list_content_by_ids(
        self,
        content_ids: list[str],
        tenant_id: str,
        school_id: str | None,
    ) -> list[AudioContent | QuizContent]:
        contents = await self._content_repo.find_by_ids(content_ids, tenant_id, school_id)
        quizzes = await self._quiz_repo.find_by_ids(content_ids, tenant_id, school_id)
        return _merge_sorted(contents, quizzes)

    async def get_content_by_id(
        self,
        content_id: str,
        tenant_id: str,
        school_id: str | None,
    ) -> AudioContent | QuizContent | None:
        doc = await self._content_repo.find_by_id_and_tenant(content_id, tenant_id, school_id)
        if doc:
            return AudioContent.from_doc(doc)
        quiz = await self._quiz_repo.find_by_id_and_tenant(content_id, tenant_id, school_id)
        if quiz:
            return QuizContent.from_doc(quiz)


    async def create_content(
        self,
        body: ContentCreateRequest,
        tenant_id: str,
        user_id: str,
        school_id: str | None,
    ) -> str:
        given = body.model_dump(
            exclude_unset=True,
            exclude={"type", "language", "tenant_id", "created_by", "school_id", "creation_time"},
        )
        given["file_url"], given["audio_content"] = await _checked_files(body.file_url, body.audio_content or [])
        dto = ContentCreate(
            **given,
            tenant_id=tenant_id,
            type=body.type,
            language=body.language,
            created_by=user_id,
            school_id=school_id,
            creation_time=int(time.time()),
        )
        doc: dict[str, Any] = dto.model_dump()
        doc["created_at"] = datetime.now(UTC)
        doc["updated_at"] = datetime.now(UTC)
        return await self._content_repo.insert_raw(doc)

    async def update_content(
        self,
        body: ContentUpdateRequest,
        tenant_id: str,
        school_id: str | None,
        is_audio_uploaded: bool,
    ) -> AudioContent | QuizContent | None:
        allowed = {"title", "theme", "description", "type", "language", "is_pull_model"}
        body_dict = body.model_dump(exclude_unset=True)
        updates: dict[str, Any] = {k: v for k, v in body_dict.items() if k in allowed}

        if is_audio_uploaded:
            if {"file_url", "audio_content"} & body.model_fields_set:
                updates["file_url"], updates["audio_content"] = await _checked_files(
                    body.file_url, body.audio_content or []
                )
            updates["is_processed"] = False
        elif "file_url" in body.model_fields_set:
            raise ValueError("Changing file_url requires is_audio_uploaded=true.")

        result = await self._content_repo.update_by_id_and_tenant(
            body.id, tenant_id, updates, school_id
        )
        if result:
            return AudioContent.from_doc(result)

        # Quiz lives in a separate collection; mirror delete_content's fallback.
        quiz_allowed = allowed | {"positive_marks", "negative_marks", "questions"}
        quiz_updates = {k: v for k, v in body_dict.items() if k in quiz_allowed}
        quiz_result = await self._quiz_repo.update_by_id_and_tenant(
            body.id, tenant_id, quiz_updates, school_id
        )
        if quiz_result:
            return QuizContent.from_doc(quiz_result)

    async def delete_content(
        self,
        content_id: str,
        tenant_id: str,
        school_id: str | None,
    ) -> int:
        matched = await self._content_repo.soft_delete_by_id_and_tenant(
            content_id, tenant_id, school_id
        )
        if matched:
            return matched
        return await self._quiz_repo.soft_delete_by_id_and_tenant(
            content_id, tenant_id, school_id
        )


    async def create_quiz(
        self,
        body: QuizCreateRequest,
        tenant_id: str,
        user_id: str,
        school_id: str | None,
    ) -> str:
        given = body.model_dump(
            exclude_unset=True,
            exclude={"type", "language", "tenant_id", "created_by", "school_id", "creation_time"},
        )
        dto = QuizCreate(
            **given,
            tenant_id=tenant_id,
            type=body.type,
            language=body.language,
            created_by=user_id,
            school_id=school_id,
            creation_time=int(time.time()),
        )
        doc: dict[str, Any] = dto.model_dump()
        return await self._quiz_repo.insert(doc)


    async def require_tenant_blob(self, url: str, tenant_id: str, school_id: str | None) -> None:
        try:
            container, blob_path = parse_blob_url(url)
        except ValueError as exc:
            raise NotFoundError("Blob") from exc
        if not await self._content_repo.find_by_blob_path(tenant_id, school_id, blob_url(container, ""), blob_path):
            raise NotFoundError("Blob")

    async def get_raw_content_by_id(self, content_id: str) -> dict[str, Any] | None:
        return await self._content_repo.find_raw_by_id(content_id)

    async def save_processed(self, content_id: str, fields: dict[str, Any]) -> None:
        await self._content_repo.save_processed(content_id, fields)

    async def extract_website(self, url: str) -> WebsiteExtractResponse:
        return await self._website_extractor.extract(url)


def _parse_cursor(cursor: str | None) -> int | None:
    """Extract creation_time int from cursor string '{creation_time}_{id}'.

    Returns None on malformed cursor (restarts pagination from beginning).
    """
    if not cursor:
        return None
    parts = cursor.split("_", 1)
    if len(parts) == 2:
        try:
            return int(parts[0])
        except ValueError:
            pass
    logger.warning("Malformed pagination cursor ignored: %r", cursor)
    return None


def get_content_service(db: AsyncDatabase = Depends(get_db)) -> ContentService:
    return ContentService(db)
