from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import ClassVar

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends
from pydantic import ValidationError
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.models.remediation_job import (
    AUTO_LANGUAGES,
    ArtifactName,
    CatalogChapter,
    JobMetrics,
    JobModels,
    JobProgress,
    JobStage,
    JobStatus,
    RemediationJob,
)
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import NotFoundError
from app.remediation.accuracy import Accuracy
from app.remediation.edit_diff import EditPair

logger = logging.getLogger(__name__)


def _oid(job_id: str) -> ObjectId:
    try:
        return ObjectId(job_id)
    except (InvalidId, TypeError) as exc:
        raise NotFoundError("Remediation job", job_id) from exc


class TextbookRemediationRepository:
    COLLECTION_NAME: ClassVar[str] = "textbookRemediationJobs"
    EDITS_COLLECTION_NAME: ClassVar[str] = "textbookRemediationEdits"

    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db[self.COLLECTION_NAME]
        self._edits = db[self.EDITS_COLLECTION_NAME]

    async def record_edit(
        self, job_id: str, previous_md: str, new_md: str, edited_by: str, changes: list[EditPair],
        accuracy: Accuracy,
    ) -> None:
        await self._edits.insert_one({
            "job_id": job_id, "timestamp": datetime.now(UTC).isoformat(), "edited_by": edited_by,
            "previous": previous_md, "new": new_md, "changes": changes, "accuracy": accuracy,
        })

    async def list_edits(self, job_id: str) -> list[dict[str, object]]:
        return await self._edits.find({"job_id": job_id}, {"_id": 0}).sort("timestamp", 1).to_list(length=None)

    @classmethod
    async def ensure_indexes(cls, db: AsyncDatabase) -> None:
        await db[cls.COLLECTION_NAME].create_index([("status", 1), ("deleted_at", 1), ("created_at", 1)])
        await db[cls.EDITS_COLLECTION_NAME].create_index([("job_id", 1), ("timestamp", 1)])

    async def create(
        self, *, job_id: ObjectId, tenant_id: str, source_name: str, source_url: str, language: str,
        target_language: str | None = None, book_id: str | None = None,
    ) -> RemediationJob:
        initial_lang = "detecting" if language in AUTO_LANGUAGES else language
        doc: dict[str, object] = {
            "_id": job_id, "tenant_id": tenant_id, "source_name": source_name, "source_url": source_url,
            "language": initial_lang, "status": JobStatus.PENDING.value, "stage": None,
            "created_at": datetime.now(UTC).isoformat(),
        }
        if target_language:
            doc["target_language"] = target_language
        if book_id:
            doc["book_id"] = book_id
        await self._col.insert_one(doc)
        return RemediationJob.from_doc(doc)

    async def get(self, tenant_id: str, job_id: str, *, include_draft: bool = True) -> RemediationJob | None:
        projection = None if include_draft else {"draft_remediated_md": 0}
        doc = await self._col.find_one({"_id": _oid(job_id), "tenant_id": tenant_id, "deleted_at": None}, projection)
        return RemediationJob.from_doc(doc) if doc else None

    async def list_jobs(
        self, tenant_id: str, *, limit: int = 20, assigned_to: str = ""
    ) -> list[RemediationJob]:
        query: dict[str, object] = {"tenant_id": tenant_id, "deleted_at": None}
        if assigned_to:
            query["assigned_to"] = assigned_to
        docs = await self._col.find(query, {"draft_remediated_md": 0}).sort("created_at", -1).to_list(length=limit)
        return self._parse(docs)

    async def get_any_tenant(self, job_id: str) -> RemediationJob | None:
        doc = await self._col.find_one({"_id": _oid(job_id), "deleted_at": None})
        return RemediationJob.from_doc(doc) if doc else None

    async def list_mapped(self, tenant_id: str | None = None, *, deleted: bool = False) -> list[RemediationJob]:
        query: dict[str, object] = {"catalog": {"$ne": None}, "deleted_at": {"$ne": None} if deleted else None}
        if tenant_id is not None:
            query["tenant_id"] = tenant_id
        return self._parse(await self._col.find(query, {"draft_remediated_md": 0}).to_list(length=None))

    async def set_catalog(self, job_id: str, catalog: CatalogChapter, *, keep_choice: bool) -> RemediationJob | None:
        update: dict[str, object] = {"catalog": catalog.model_dump(by_alias=True)}
        if not keep_choice:
            update["catalog_chosen_at"] = None
        return await self._update(job_id, update)

    async def set_chosen(self, job_id: str) -> RemediationJob | None:
        return await self._update(job_id, {"catalog_chosen_at": datetime.now(UTC).isoformat()})

    @staticmethod
    def _parse(docs: list[dict[str, object]]) -> list[RemediationJob]:
        jobs = []
        for d in docs:
            try:
                jobs.append(RemediationJob.from_doc(d))
            except ValidationError as exc:
                logger.error("remediation: skipping malformed job doc _id=%s: %s", d.get("_id"), exc)
        return jobs

    async def list_by_book(
        self, tenant_id: str, book_ids: list[str], *, include_draft: bool = False
    ) -> list[RemediationJob]:
        docs = await self._col.find(
            {"tenant_id": tenant_id, "deleted_at": None, "book_id": {"$in": book_ids}},
            None if include_draft else {"draft_remediated_md": 0},
        ).to_list(length=None)
        return self._parse(docs)

    async def _update(self, job_id: str, fields: dict[str, object]) -> RemediationJob | None:
        doc = await self._col.find_one_and_update(
            {"_id": _oid(job_id)}, {"$set": fields}, return_document=ReturnDocument.AFTER
        )
        return RemediationJob.from_doc(doc) if doc else None

    async def soft_delete(self, tenant_id: str, job_id: str) -> RemediationJob | None:
        doc = await self._col.find_one_and_update(
            {"_id": _oid(job_id), "tenant_id": tenant_id},
            {"$set": {"deleted_at": datetime.now(UTC).isoformat()}},
            return_document=ReturnDocument.AFTER,
        )
        return RemediationJob.from_doc(doc) if doc else None

    async def set_assignment(
        self, tenant_id: str, job_id: str, assigned_to: str
    ) -> RemediationJob | None:
        doc = await self._col.find_one_and_update(
            {"_id": _oid(job_id), "tenant_id": tenant_id, "deleted_at": None},
            {"$set": {"assigned_to": assigned_to}},
            return_document=ReturnDocument.AFTER,
        )
        return RemediationJob.from_doc(doc) if doc else None

    async def claim_next_pending(self) -> RemediationJob | None:
        doc = await self._col.find_one_and_update(
            {"status": JobStatus.PENDING, "deleted_at": None},
            {"$set": {"status": JobStatus.RUNNING, "stage": JobStage.OCR}},
            sort=[("created_at", 1)],
            return_document=ReturnDocument.AFTER,
        )
        return RemediationJob.from_doc(doc) if doc else None

    async def set_stage(self, job_id: str, stage: JobStage) -> RemediationJob | None:
        return await self._update(job_id, {"stage": stage})

    async def update_progress(self, job_id: str, progress: JobProgress) -> RemediationJob | None:
        return await self._update(job_id, {"progress": progress.model_dump()})

    async def update_language(self, job_id: str, code: str, name: str) -> RemediationJob | None:
        return await self._update(job_id, {"language": code, "detected_language": name})

    async def update_metrics(self, job_id: str, metrics: JobMetrics) -> RemediationJob | None:
        return await self._update(job_id, {"metrics": metrics.model_dump()})

    async def update_models(self, job_id: str, models: JobModels) -> RemediationJob | None:
        return await self._update(job_id, {"models": models.model_dump()})

    async def update_source_page_count(self, job_id: str, page_count: int) -> RemediationJob | None:
        return await self._update(job_id, {"source_page_count": page_count})

    async def update_draft(self, job_id: str, draft_md: str, draft_url: str | None = None) -> RemediationJob | None:
        # The job is open again, so its old score no longer applies.
        update: dict[str, object] = {
            "draft_remediated_md": draft_md, "status": JobStatus.IN_REVIEW,
            "edit_accuracy": 0.0, "edit_chars_changed": 0, "edit_chars_total": 0,
        }
        if draft_url:
            update[f"artifacts.{ArtifactName.DRAFT}"] = draft_url
        return await self._update(job_id, update)

    async def mark_verified(
        self,
        job_id: str,
        *,
        verified_by: str,
        title: str = "",
        accuracy: Accuracy,
    ) -> RemediationJob | None:
        update: dict[str, object] = {
            "status": JobStatus.VERIFIED,
            "verified_by": verified_by,
            "verified_at": datetime.now(UTC).isoformat(),
            "edit_accuracy": accuracy["percent"],
            "edit_chars_changed": accuracy["distance"],
            "edit_chars_total": accuracy["length"],
        }
        if title:
            update["title"] = title
        return await self._update(job_id, update)

    async def record_artifacts(
        self, job_id: str, artifacts: dict[ArtifactName, str], counts: dict[str, int]
    ) -> RemediationJob | None:
        update: dict[str, object] = {f"artifacts.{name}": url for name, url in artifacts.items()}
        update.update({f"counts.{name}": value for name, value in counts.items()})
        return await self._update(job_id, update)

    async def set_translation_error(self, job_id: str, message: str | None) -> RemediationJob | None:
        return await self._update(job_id, {"translation_error": message})

    async def finish(self, job_id: str, status: JobStatus, *, error: str | None = None) -> RemediationJob | None:
        return await self._update(
            job_id, {"status": status, "error": error, "finished_at": datetime.now(UTC).isoformat()}
        )

    async def reconcile_interrupted_jobs(self) -> int:
        result = await self._col.update_many(
            {"status": JobStatus.RUNNING},
            {"$set": {"status": JobStatus.FAILED, "error": "interrupted by restart", "finished_at": datetime.now(UTC).isoformat()}},
        )
        return result.modified_count


def get_textbook_remediation_repo(db: AsyncDatabase = Depends(get_db)) -> TextbookRemediationRepository:
    return TextbookRemediationRepository(db)
