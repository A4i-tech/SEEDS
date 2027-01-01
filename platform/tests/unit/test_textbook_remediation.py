from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from bson import ObjectId
from pydantic import ValidationError as PydanticValidationError

from app.consumers.textbook_remediation_consumer import (
    _process_job,
    _resolve_language,
    _resolve_models,
    _upload_images,
)
from app.controllers.textbook_remediation_controller import (
    assign_remediation_job,
    get_remediation_artifact,
    get_remediation_image,
    get_remediation_job,
    get_remediation_page,
    get_review_summary,
    list_remediation_jobs,
    require_remediation_access,
    save_remediation_draft,
    verify_remediation_job,
)
from app.models.remediation_job import (
    STAGES,
    ArtifactName,
    AssignJobRequest,
    JobStage,
    JobStatus,
    RemediationJob,
    artifact_filename,
)
from app.models.requests.auth_requests import VolunteerCreateRequest
from app.models.requests.textbook_requests import (
    CreateJobRequest,
    DraftUpdateRequest,
    VerifyJobRequest,
)
from app.models.user import UserCreate, UserRole
from app.platform.auth.hashing import hash_password
from app.platform.error_handling import AppError, ForbiddenError, NotFoundError, ValidationError
from app.platform.settings import Settings
from app.platform.telemetry import configure_telemetry
from app.remediation.accuracy import score_edit
from app.repositories.textbook_remediation_repository import TextbookRemediationRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from app.services.textbook_book import TextbookBookService
from app.services.textbook_remediation import TextbookRemediationService
from app.services.volunteer_service import VolunteerService
from tests.support.mongomock_async import AsyncMongoMockClient


@pytest.fixture
def db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture
def repo(db):
    return TextbookRemediationRepository(db)


async def _create(repo, tenant_id="tenant-a"):
    return await repo.create(
        job_id=ObjectId(), tenant_id=tenant_id, source_name="book.pdf",
        source_url="https://blob/source.pdf", language="kn",
    )


@pytest.mark.asyncio
async def test_create_starts_pending_with_no_stage(repo):
    job = await _create(repo)
    assert (job.status, job.stage, job.artifacts, job.counts) == ("pending", None, {}, {})
    assert (await repo.get("tenant-a", job.job_id)).source_name == "book.pdf"


@pytest.mark.asyncio
async def test_get_is_tenant_scoped(repo):
    job = await _create(repo)
    assert await repo.get("tenant-b", job.job_id) is None


@pytest.mark.asyncio
async def test_get_hides_a_soft_deleted_job(repo):
    job = await _create(repo)
    await repo.soft_delete("tenant-a", job.job_id)
    assert await repo.get("tenant-a", job.job_id) is None


@pytest.mark.asyncio
async def test_claim_skips_a_soft_deleted_pending_job(repo):
    job = await _create(repo)
    await repo.soft_delete("tenant-a", job.job_id)
    assert await repo.claim_next_pending() is None


@pytest.mark.asyncio
async def test_claim_moves_one_job_to_running_at_ocr(repo):
    job = await _create(repo)
    claimed = await repo.claim_next_pending()
    assert (claimed.job_id, claimed.status, claimed.stage) == (job.job_id, "running", "ocr")
    assert await repo.claim_next_pending() is None


@pytest.mark.asyncio
async def test_record_artifacts_merges_rather_than_replaces(repo):
    job = await _create(repo)
    await repo.record_artifacts(job.job_id, {"raw": "https://blob/raw.md"}, {"raw_chars": 10})
    job = await repo.record_artifacts(job.job_id, {"docx": "https://blob/d.docx"}, {"findings": 3})
    assert job.artifacts == {"raw": "https://blob/raw.md", "docx": "https://blob/d.docx"}
    assert job.counts == {"raw_chars": 10, "findings": 3}


@pytest.mark.asyncio
async def test_finish_records_status_and_error(repo):
    job = await _create(repo)
    job = await repo.finish(job.job_id, JobStatus.FAILED, error="ocr failed")
    assert (job.status, job.error) == ("failed", "ocr failed")
    assert job.finished_at is not None


@pytest.mark.asyncio
async def test_reconcile_fails_jobs_stranded_by_a_restart(repo):
    job = await _create(repo)
    await repo.claim_next_pending()
    assert await repo.reconcile_interrupted_jobs() == 1
    assert (await repo.get("tenant-a", job.job_id)).status == "failed"


def test_serialize_job_numbers_the_stage_for_a_progress_bar():
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn",
        status="running", stage="review",
    )
    payload = TextbookRemediationService.serialize_job(job)
    assert (payload.stage_index, payload.stage_count) == (2, len(STAGES))


def test_serialize_job_reports_stage_zero_before_the_first_stage():
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn",
        status="pending", stage=None,
    )
    assert TextbookRemediationService.serialize_job(job).stage_index == 0


@pytest.mark.asyncio
async def test_subscribe_ends_on_a_finished_job(repo, db):
    job = await _create(repo)
    await repo.finish(job.job_id, JobStatus.READY_TO_REVIEW)
    events = [e async for e in TextbookRemediationService(db, _StubBlob()).subscribe("tenant-a", job.job_id, interval=0)]
    assert [e["event"] for e in events] == ["done"]


@pytest.mark.asyncio
async def test_subscribe_yields_each_change_then_done(repo, db):
    job = await _create(repo)
    await repo.claim_next_pending()

    events = []
    async for event in TextbookRemediationService(db, _StubBlob()).subscribe("tenant-a", job.job_id, interval=0):
        events.append(event)
        if len(events) == 1:
            await repo.set_stage(job.job_id, JobStage.REVIEW)
        elif len(events) == 2:
            await repo.finish(job.job_id, JobStatus.READY_TO_REVIEW)
    assert [e["event"] for e in events] == ["progress", "progress", "done"]
    assert [e["job"]["stage"] for e in events] == ["ocr", "review", "review"]


@pytest.mark.asyncio
async def test_subscribe_stops_on_an_unknown_job(repo, db):
    assert [e async for e in TextbookRemediationService(db, _StubBlob()).subscribe("tenant-a", "000000000000000000000000", interval=0)] == []



class _StubUpload:
    def __init__(self, data: bytes, content_type: str = "application/pdf", filename: str = "book.pdf"):
        import io

        self.file = io.BytesIO(data)
        self.content_type, self.filename = content_type, filename

    async def read(self, size: int = -1) -> bytes:
        return self.file.read(size)

    async def seek(self, offset: int) -> None:
        self.file.seek(offset)


async def _chunked(data: bytes, size: int = 8):
    for i in range(0, len(data), size):
        yield data[i:i + size]


class _StubBlob:
    def __init__(self, downloads: dict[str, bytes] | None = None):
        self.uploaded: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self._downloads = downloads or {}

    async def upload_file(self, container, blob_name, data, content_type):
        self.uploaded[blob_name] = data.read() if hasattr(data, "read") else data
        return f"https://blob/{blob_name}"

    async def delete_blob(self, container, blob_path):
        self.deleted.append(blob_path)
        return True

    async def download_from_url(self, url):
        if url in self._downloads:
            return self._downloads[url]
        return self.uploaded[url.removeprefix("https://blob/")]

    async def download_file(self, container, blob_path):
        if blob_path not in self._downloads:
            raise FileNotFoundError(blob_path)
        return self._downloads[blob_path]

    async def download_chunks(self, container, blob_path):
        if blob_path not in self._downloads:
            raise FileNotFoundError(blob_path)
        return _chunked(self._downloads[blob_path])

    async def download_chunks_from_url(self, url):
        return _chunked(self._downloads[url])

    async def blob_size(self, container, blob_path):
        if blob_path not in self._downloads:
            raise FileNotFoundError(blob_path)
        return len(self._downloads[blob_path])


@pytest.mark.asyncio
async def test_remediation_access_allows_the_content_roles_and_blocks_teachers():
    for role in ("tenant", "co_admin", "school_admin", "content_creator"):
        assert await require_remediation_access(user={"role": role}) == {"role": role}
    with pytest.raises(ForbiddenError):
        await require_remediation_access(user={"role": "teacher"})


@pytest.mark.asyncio
async def test_create_job_uploads_the_pdf_and_stores_its_url(repo, db):
    blob = _StubBlob()
    service = TextbookRemediationService(db, blob)
    result = await service.create(
        "tenant-a", file=_StubUpload(b"%PDF-1.7 body"),
        payload=CreateJobRequest(language="kn", target_language=""),
    )
    job = await repo.get("tenant-a", result.job_id)
    assert job.source_url == f"https://blob/textbook-remediation/{job.job_id}/source.pdf"
    assert (job.status, job.language, job.source_name) == ("pending", "kn", "book.pdf")
    assert blob.uploaded[f"textbook-remediation/{job.job_id}/source.pdf"] == b"%PDF-1.7 body"
    assert job.target_language is None


@pytest.mark.asyncio
async def test_create_job_stores_the_target_language_when_given(repo, db):
    service = TextbookRemediationService(db, _StubBlob())
    result = await service.create(
        "tenant-a", file=_StubUpload(b"%PDF-1.7 body"),
        payload=CreateJobRequest(language="kn", target_language="hi"),
    )
    job = await repo.get("tenant-a", result.job_id)
    assert job.target_language == "hi"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("upload", "language", "message"),
    [
        (_StubUpload(b"%PDF-1.7", content_type="text/plain"), "en", "Expected a PDF"),
        (_StubUpload(b"MZ not a pdf"), "en", "not a PDF"),
        (_StubUpload(b"%PDF-1.7"), "kn; rm -rf /", "is not a supported language"),
        (_StubUpload(b"%PDF-1.7" + b"0" * (10 * 1024 * 1024)), "en", "The limit is 10 MB"),
    ],
)
async def test_create_job_rejects_bad_input(repo, db, upload, language, message):
    with pytest.raises(ValidationError, match=message):
        payload = CreateJobRequest(language=language)
        service = TextbookRemediationService(db, _StubBlob())
        await service.create("tenant-a", file=upload, payload=payload)


@pytest.mark.asyncio
async def test_artifact_bytes_rejects_an_unknown_name(repo, db):
    job = await _create(repo)
    with pytest.raises(ValidationError, match="Unknown artifact"):
        await TextbookRemediationService(db, _StubBlob()).artifact_bytes(job, "../secrets")


@pytest.mark.asyncio
async def test_artifact_bytes_404s_before_the_stage_that_writes_it_has_run(repo, db):
    job = await _create(repo)
    with pytest.raises(NotFoundError):
        await TextbookRemediationService(db, _StubBlob()).artifact_bytes(job, "docx")


@pytest.mark.asyncio
async def test_artifact_bytes_serves_the_recorded_url(repo, db):
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"corrected": "https://blob/c.md"}, {})
    data, content_type = await TextbookRemediationService(db, _StubBlob({"https://blob/c.md": b"# hello"})).artifact_bytes(job, "corrected")
    assert (data, content_type) == (b"# hello", "text/markdown")


@pytest.mark.asyncio
async def test_artifact_bytes_resolves_source_to_the_job_source_url(repo, db):
    created = await _create(repo)
    data, content_type = await TextbookRemediationService(
        db, _StubBlob({"https://blob/source.pdf": b"%PDF-1.7 source bytes"})).artifact_bytes(created, "source")
    assert (data, content_type) == (b"%PDF-1.7 source bytes", "application/pdf")


@pytest.mark.asyncio
async def test_get_remediation_artifact_serves_the_source_pdf_to_the_owning_tenant(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(
        db, _StubBlob({"https://blob/source.pdf": b"%PDF-1.7 source bytes"}))
    response = await get_remediation_artifact(
        created.job_id, "source",
        user={"tenant_id": "tenant-a"}, service=service,
    )
    body = b"".join([chunk async for chunk in response.body_iterator])
    assert body == b"%PDF-1.7 source bytes"
    assert response.media_type == "application/pdf"


@pytest.mark.asyncio
async def test_get_remediation_artifact_blocks_a_different_tenant_from_the_source_pdf(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(NotFoundError):
        await get_remediation_artifact(
            created.job_id, "source",
            user={"tenant_id": "tenant-b"}, service=service,
        )


@pytest.mark.asyncio
async def test_get_remediation_image_serves_the_owning_tenant(repo, db):
    created = await _create(repo)
    blob_path = f"textbook-remediation/{created.job_id}/images/fig1.png"
    service = TextbookRemediationService(db, _StubBlob({blob_path: b"png-bytes"}))
    response = await get_remediation_image(
        created.job_id, "fig1.png",
        user={"tenant_id": "tenant-a"}, service=service,
    )
    body = b"".join([chunk async for chunk in response.body_iterator])
    assert body == b"png-bytes"


@pytest.mark.asyncio
async def test_get_remediation_image_blocks_a_different_tenant(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(NotFoundError):
        await get_remediation_image(
            created.job_id, "fig1.png",
            user={"tenant_id": "tenant-b"}, service=service,
        )


@pytest.mark.asyncio
async def test_get_remediation_page_serves_the_owning_tenant(repo, db):
    created = await _create(repo)
    await repo.update_source_page_count(created.job_id, 2)
    blob_path = f"textbook-remediation/{created.job_id}/pages/1.jpg"
    service = TextbookRemediationService(db, _StubBlob({blob_path: b"jpg-bytes"}))
    response = await get_remediation_page(
        created.job_id, 1,
        user={"tenant_id": "tenant-a"}, service=service,
    )
    body = b"".join([chunk async for chunk in response.body_iterator])
    assert body == b"jpg-bytes"
    assert response.media_type == "image/jpeg"


@pytest.mark.asyncio
async def test_get_remediation_page_blocks_a_different_tenant(repo, db):
    created = await _create(repo)
    await repo.update_source_page_count(created.job_id, 2)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(NotFoundError):
        await get_remediation_page(
            created.job_id, 1,
            user={"tenant_id": "tenant-b"}, service=service,
        )


@pytest.mark.asyncio
async def test_get_remediation_page_404s_out_of_range(repo, db):
    created = await _create(repo)
    await repo.update_source_page_count(created.job_id, 2)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(NotFoundError):
        await get_remediation_page(
            created.job_id, 3,
            user={"tenant_id": "tenant-a"}, service=service,
        )
    with pytest.raises(NotFoundError):
        await get_remediation_page(
            created.job_id, 0,
            user={"tenant_id": "tenant-a"}, service=service,
        )


@pytest.mark.asyncio
async def test_get_remediation_page_409s_while_pages_are_still_rendering(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(AppError) as exc_info:
        await get_remediation_page(
            created.job_id, 1,
            user={"tenant_id": "tenant-a"}, service=service,
        )
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_get_remediation_page_404s_when_finished_job_has_no_page_images(repo, db):
    created = await _create(repo)
    await repo.finish(created.job_id, JobStatus.READY_TO_REVIEW)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(NotFoundError):
        await get_remediation_page(
            created.job_id, 1,
            user={"tenant_id": "tenant-a"}, service=service,
        )


@pytest.mark.asyncio
async def test_save_draft_and_verify_job(repo, db):
    created = await _create(repo)
    blob = _StubBlob()
    service = TextbookRemediationService(db, blob)
    res = await save_remediation_draft(
        created.job_id,
        DraftUpdateRequest(draft_md="# Corrected title\n\nParagraph text"),
        user={"tenant_id": "tenant-a"},
        service=service,
    )
    assert res.status == "in_review"
    assert res.draft_remediated_md == "# Corrected title\n\nParagraph text"
    assert f"textbook-remediation/{created.job_id}/remediated.draft.md" in blob.uploaded

    verified = await verify_remediation_job(
        created.job_id,
        VerifyJobRequest(title="TN Maths Grade 5 Verified"),
        user={"tenant_id": "tenant-a", "sub": "reviewer@seeds.org"},
        service=service,
    )
    assert verified.status == "verified"
    assert verified.title == "TN Maths Grade 5 Verified"
    assert verified.verified_by == "reviewer@seeds.org"
    assert verified.verified_at is not None


@pytest.mark.asyncio
async def test_verify_rejects_user_without_identity(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(db, _StubBlob())
    with pytest.raises(KeyError):
        await verify_remediation_job(
            created.job_id,
            VerifyJobRequest(title="T"),
            user={"tenant_id": "tenant-a"},
            service=service,
        )


@pytest.mark.asyncio
async def test_review_summary(repo, db):
    created = await _create(repo)
    service = TextbookRemediationService(db, _StubBlob())
    summary = await get_review_summary(
        created.job_id,
        user={"tenant_id": "tenant-a"},
        service=service,
    )
    assert summary.job_id == created.job_id
    assert (summary.diagrams_described_count, summary.flagged_items_count) == (0, 0)


@pytest.mark.asyncio
async def test_review_summary_skips_a_null_rule_without_dropping_later_rows(repo, db):
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"remediation": "https://blob/r.jsonl"}, {})
    lines = "\n".join([
        json.dumps({"rule": None}),
        json.dumps({"rule": "table_summary", "id": "t1"}),
    ])
    service = TextbookRemediationService(db, _StubBlob({"https://blob/r.jsonl": lines.encode("utf-8")}))
    summary = await get_review_summary(
        job.job_id,
        user={"tenant_id": "tenant-a"},
        service=service,
    )
    assert [t["id"] for t in summary.tables] == ["t1"]


@pytest.mark.asyncio
async def test_removed_text_reaches_the_review_summary(repo, db):
    job = await repo.record_artifacts((await _create(repo)).job_id, {"unresolved": "https://blob/u.jsonl"}, {})
    record = {"page": 2, "type": "removed_text", "text": "ISBN 978-93-5292-000-0", "reason": "print information", "needs_check": False}
    blob = _StubBlob({"https://blob/u.jsonl": json.dumps(record).encode("utf-8")})

    (item,) = (await get_review_summary(job.job_id, user={"tenant_id": "tenant-a"}, service=TextbookRemediationService(db, blob))).flagged_items

    assert (item.type, item.text, item.needs_check) == ("removed_text", "ISBN 978-93-5292-000-0", False)


@pytest.mark.asyncio
async def test_review_summary_reads_a_failed_upload_stored_without_needs_check(repo, db):
    job = await repo.record_artifacts((await _create(repo)).job_id, {"unresolved": "https://blob/u.jsonl"}, {})
    old = {"id": "image_a_1_img.jpg", "type": "image_upload_failed", "text": "a_1_img.jpg", "reason": "failed"}
    new = {"id": "u2", "page": 2, "type": "removed_text", "text": "x", "reason": "print", "needs_check": False}
    blob = _StubBlob({"https://blob/u.jsonl": f"{json.dumps(old)}\n{json.dumps(new)}".encode()})

    summary = await get_review_summary(job.job_id, user={"tenant_id": "tenant-a"}, service=TextbookRemediationService(db, blob))

    assert [(i.id, i.needs_check) for i in summary.flagged_items] == [(old["id"], True), ("u2", False)]
    assert not summary.incomplete


@pytest.mark.asyncio
async def test_review_summary_reassembles_lines_split_across_chunks(repo, db):
    created = await _create(repo)
    alt = "\n".join([
        json.dumps({"id": "d1", "image_name": "fig1.png", "alt_text": "A chart"}),
        json.dumps({"id": "d2", "image_name": "fig2.png", "alt_text": "A graph"}),
    ])
    unresolved = json.dumps({"id": "u1", "type": "unresolved_figure", "reason": "blurry", "needs_check": True})
    remediation = "\n".join([
        json.dumps({"rule": "table_summary", "id": "t1"}),
        json.dumps({"rule": "other"}),
    ])
    job = await repo.record_artifacts(created.job_id, {
        "alt": "https://blob/alt.jsonl",
        "unresolved": "https://blob/unresolved.jsonl",
        "remediation": "https://blob/remediation.jsonl",
    }, {})
    blob = _StubBlob({
        "https://blob/alt.jsonl": alt.encode("utf-8"),
        "https://blob/unresolved.jsonl": unresolved.encode("utf-8"),
        "https://blob/remediation.jsonl": remediation.encode("utf-8"),
    })
    summary = await get_review_summary(job.job_id, user={"tenant_id": "tenant-a"}, service=TextbookRemediationService(db, blob))
    assert [d.id for d in summary.diagrams] == ["d1", "d2"]
    assert [f.id for f in summary.flagged_items] == ["u1"]
    assert [t["id"] for t in summary.tables] == ["t1"]
    assert summary.incomplete is False


@pytest.mark.asyncio
async def test_iter_jsonl_lines_reassembles_a_line_split_across_chunks():
    async def chunks():
        yield b'{"id": 1, "na'
        yield b'me": "a"}\n{"id": 2}\n'

    lines = [json.loads(line) async for line in TextbookRemediationService._iter_jsonl_lines(chunks())]
    assert lines == [{"id": 1, "name": "a"}, {"id": 2}]


@pytest.mark.asyncio
async def test_findings_page_pages_correctly_across_chunk_boundaries(repo, db):
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"findings": "https://blob/f.jsonl"}, {})
    lines = "\n".join(json.dumps({"id": i}) for i in range(5))
    blob = _StubBlob({"https://blob/f.jsonl": lines.encode("utf-8")})
    page = await TextbookRemediationService(db, blob).findings_page(job, "findings", limit=2, offset=1)
    assert [f["id"] for f in page.findings] == [1, 2]
    assert (page.total, page.offset, page.has_more) == (5, 1, True)


class _FailingBlob:
    async def upload_file(self, *args, **kwargs):
        raise RuntimeError("blob storage is down")


@pytest.mark.asyncio
async def test_create_job_inserts_nothing_when_the_upload_fails(repo, db):
    service = TextbookRemediationService(db, _FailingBlob())
    with pytest.raises(RuntimeError, match="blob storage is down"):
        await service.create(
            "tenant-a", file=_StubUpload(b"%PDF-1.7 body"),
            payload=CreateJobRequest(language="kn"),
        )
    assert await repo.list_jobs("tenant-a") == []


@pytest.mark.asyncio
async def test_consumer_upload_raises_when_a_required_artifact_is_missing(tmp_path):
    from app.consumers.textbook_remediation_consumer import _upload
    from app.models.remediation_job import ArtifactName

    with pytest.raises(RuntimeError, match="raw.md"):
        await _upload(_StubBlob(), "job1", tmp_path, ArtifactName.RAW)


@pytest.mark.asyncio
async def test_a_failed_image_upload_reaches_the_review_summary(repo, db, tmp_path, monkeypatch):
    (tmp_path / "0a1b2c3d4e5f_7_img.png").write_bytes(b"img-bytes")
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.asyncio.sleep", AsyncMock())

    assert await _upload_images(_FailingBlob(), "job1", tmp_path, out) == 1

    job = await repo.record_artifacts((await _create(repo)).job_id, {"unresolved": "https://blob/u.jsonl"}, {})
    blob = _StubBlob({"https://blob/u.jsonl": (out / artifact_filename(ArtifactName.UNRESOLVED)).read_bytes()})
    summary = await get_review_summary(job.job_id, user={"tenant_id": "tenant-a"}, service=TextbookRemediationService(db, blob))

    (item,) = summary.flagged_items
    assert (item.type, item.page, item.needs_check, summary.incomplete) == ("image_upload_failed", 7, True, False)
    assert "Image upload failed after 3 attempts" in item.reason


@pytest.mark.asyncio
async def test_upload_source_pages_renders_and_uploads_each_page(tmp_path):
    import pypdfium2 as pdfium

    from app.consumers.textbook_remediation_consumer import _upload_source_pages

    doc = pdfium.PdfDocument.new()
    doc.new_page(200, 300)
    doc.new_page(200, 300)
    pdf_path = tmp_path / "book.pdf"
    doc.save(pdf_path)
    doc.close()

    blob = _StubBlob()
    page_count = await _upload_source_pages(blob, "job1", pdf_path)

    assert page_count == 2
    assert set(blob.uploaded) == {
        "textbook-remediation/job1/pages/1.jpg",
        "textbook-remediation/job1/pages/2.jpg",
    }
    assert all(data[:2] == b"\xff\xd8" for data in blob.uploaded.values())


def test_render_page_jpeg_caps_an_oversized_page():
    import io

    import pypdfium2 as pdfium
    from PIL import Image

    from app.consumers.textbook_remediation_consumer import MAX_PAGE_PX, _render_page_jpeg

    doc = pdfium.PdfDocument.new()
    doc.new_page(14000, 10000)
    with Image.open(io.BytesIO(_render_page_jpeg(doc, 0))) as image:
        assert max(image.size) <= MAX_PAGE_PX


@pytest.mark.parametrize(
    ("chosen", "printed", "expected"),
    [("mr", "hi", ("mr", "Marathi")), ("auto", "hi", ("hi", "Hindi")), ("auto", "", ("en", "English")), ("auto", "xx?", ("en", "English"))],
)
def test_the_chosen_language_wins_over_the_detected_one(tmp_path, chosen, printed, expected):
    raw = tmp_path / "raw.md"
    raw.write_text("All living organisms require food to grow.", encoding="utf-8")

    assert _resolve_language(chosen, {"metadata": {"book": {"language_code": printed}}}, raw) == expected


def test_resolve_language_returns_none_when_nothing_is_detectable(tmp_path):
    raw = tmp_path / "raw.md"
    raw.write_text("12 + 3", encoding="utf-8")

    assert _resolve_language("auto", {"metadata": {"book": {"language_code": ""}}}, raw) is None


@pytest.mark.asyncio
async def test_update_source_page_count_stores_the_count(repo):
    job = await _create(repo)
    updated = await repo.update_source_page_count(job.job_id, 2)
    assert updated.source_page_count == 2


@pytest.mark.asyncio
async def test_verify_job_uploads_go_under_the_verified_path(repo, monkeypatch, db):
    created = await _create(repo)
    job = await repo.update_draft(created.job_id, "# Title\n\nBody")

    def _fake_compile(markdown, out_dir):
        docx = out_dir / "remediated.docx"
        docx.write_bytes(b"docx-bytes")
        tex = out_dir / "remediated.tex"
        tex.write_bytes(b"tex-bytes")
        return docx, tex, None

    monkeypatch.setattr(TextbookRemediationService, "compile_verified", staticmethod(_fake_compile))
    blob = _StubBlob()

    await TextbookRemediationService(db, blob).verify_job(job, title="Title", verified_by="reviewer@seeds.org", edited_by="reviewer@seeds.org")

    assert f"textbook-remediation/{created.job_id}/verified/remediated.docx" in blob.uploaded
    assert f"textbook-remediation/{created.job_id}/verified/remediated.tex" in blob.uploaded


_YAML_STEPS = """
- agent: extract
  config:
    path: ".metadata.proposals"
    model: ${{.config.verify_model}}
- agent: extract
  config:
    path: ".metadata.accessibility"
    model: ${{.config.verify_model}}
- agent: extract
  config:
    path: ".metadata.decisions"
{block_tree_config}
"""


def _write_pipeline_yaml(tmp_path, block_tree_model_line=""):
    content = "parameters:\n  properties:\n    verify_model:\n      default: azure-responses:gpt-4.1-mini\nsteps:" + \
        _YAML_STEPS.format(block_tree_config=block_tree_model_line)
    path = tmp_path / "pipeline.yaml"
    path.write_text(content, encoding="utf-8")
    return path


def test_resolve_models_falls_back_to_omni_default_when_block_tree_step_has_no_model(monkeypatch, tmp_path):
    path = _write_pipeline_yaml(tmp_path, "")
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.PIPELINE_PATH", path)
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.omni_settings.default_chat_completion_model", "omni-default")
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.get_settings", lambda: SimpleNamespace(mistral_ocr_model=None, default_chat_completion_model=""))
    monkeypatch.delenv("MISTRAL_OCR_MODEL", raising=False)
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn", status="running", stage="ocr",
    )
    models = _resolve_models(job)
    assert models.verify == "azure-responses:gpt-4.1-mini"
    assert models.alt_text == "azure-responses:gpt-4.1-mini"
    assert models.block_tree == "omni-default"
    assert models.ocr is None
    assert models.translation is None


def test_resolve_models_reads_block_tree_model_when_step_declares_it(monkeypatch, tmp_path):
    path = _write_pipeline_yaml(tmp_path, '    model: ${.config.verify_model}\n')
    monkeypatch.setenv("DEFAULT_CHAT_COMPLETION_MODEL", "")
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.PIPELINE_PATH", path)
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn", status="running", stage="ocr",
    )
    models = _resolve_models(job)
    assert models.block_tree == "azure-responses:gpt-4.1-mini"


@pytest.mark.asyncio
async def test_the_configured_chat_model_runs_the_pipeline_and_is_reported(monkeypatch):
    monkeypatch.setenv("DEFAULT_CHAT_COMPLETION_MODEL", "azure-responses:configured")
    run = AsyncMock(side_effect=RuntimeError("stop after the pipeline call"))
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.run_pipeline", run)
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer._upload_source_pages", AsyncMock(return_value=1))
    service = AsyncMock()
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn", status="running", stage="ocr",
    )

    with pytest.raises(RuntimeError, match="stop after"):
        await _process_job(job, service, AsyncMock())

    assert run.await_args.args[3]["verify_model"] == "azure-responses:configured"
    models = service.update_models.await_args.args[1]
    assert {models.verify, models.block_tree, models.alt_text} == {"azure-responses:configured"}


@pytest.mark.asyncio
async def test_translation_uses_the_stored_code(monkeypatch):
    consumer = "app.consumers.textbook_remediation_consumer."
    metrics = {"total_pages": 1, "processed_pages": 1, "diagrams_described": 0, "tables_fixed": 0, "flagged_items_count": 0}
    translate = AsyncMock(return_value={"translated_md": "u"})
    monkeypatch.setattr(consumer + "run_pipeline", AsyncMock(return_value={"metadata": {"book": {"language_code": "mar"}}}))
    monkeypatch.setattr(consumer + "_upload_source_pages", AsyncMock(return_value=1))
    monkeypatch.setattr(consumer + "render_remediation", lambda ctx, out: {"metrics": metrics})
    monkeypatch.setattr(consumer + "_upload", AsyncMock(return_value={}))
    monkeypatch.setattr(consumer + "run_translation", translate)
    service = AsyncMock()
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="detecting", target_language="en",
        status="running", stage="ocr",
    )

    await _process_job(job, service, AsyncMock())

    service.update_language.assert_awaited_once_with("j", "mr", "Marathi")
    assert translate.await_args.args[2:4] == ("en", "mr")


@pytest.mark.asyncio
async def test_a_job_without_a_language_finishes_with_a_warning_and_counts_failed_images(monkeypatch):
    consumer = "app.consumers.textbook_remediation_consumer."
    metrics = {"total_pages": 1, "processed_pages": 1, "diagrams_described": 0, "tables_fixed": 0, "flagged_items_count": 1}

    def render(ctx, out):
        (out / artifact_filename(ArtifactName.RAW)).write_text("12 + 3", encoding="utf-8")
        return {"metrics": metrics}

    monkeypatch.setattr(consumer + "run_pipeline", AsyncMock(return_value={"metadata": {"book": {"language_code": ""}}}))
    monkeypatch.setattr(consumer + "_upload_source_pages", AsyncMock(return_value=1))
    monkeypatch.setattr(consumer + "render_remediation", render)
    monkeypatch.setattr(consumer + "_upload_images", AsyncMock(return_value=2))
    monkeypatch.setattr(consumer + "_upload", AsyncMock(return_value={}))
    service = AsyncMock()
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="detecting", status="running", stage="ocr",
    )

    await _process_job(job, service, AsyncMock())

    service.update_language.assert_not_awaited()
    assert "Could not detect the document language" in service.finish.await_args.kwargs["error"]
    assert service.update_metrics.await_args.args[1].flagged_items_count == 3


def test_resolve_models_finds_every_model_step_of_the_shipped_pipeline():
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn", status="running", stage="ocr",
    )
    models = _resolve_models(job)
    assert models.verify and models.block_tree and models.alt_text


def test_resolve_models_sets_translation_when_target_language_requested(monkeypatch, tmp_path):
    path = _write_pipeline_yaml(tmp_path, "")
    monkeypatch.setattr("app.consumers.textbook_remediation_consumer.PIPELINE_PATH", path)
    job = RemediationJob(
        job_id="j", tenant_id="t", source_name="book.pdf", source_url="u", language="kn", status="running", stage="ocr",
        target_language="hi",
    )
    models = _resolve_models(job)
    assert models.translation == "azure"


@pytest.mark.asyncio
async def test_verify_job_appends_an_edit_record_against_the_remediated_artifact(repo, monkeypatch, db):
    monkeypatch.setattr(TextbookRemediationService, "compile_verified", staticmethod(lambda markdown, out_dir: (None, None, None)))
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"remediated": "https://blob/remediated.md"}, {})
    job = await repo.update_draft(job.job_id, "# Edited once", "https://blob/draft.md")
    blob = _StubBlob({"https://blob/remediated.md": b"# Original"})

    await TextbookRemediationService(db, blob).verify_job(job, title="Title", verified_by="reviewer@seeds.org", edited_by="teacher@seeds.org")

    (record,) = await repo.list_edits(job.job_id)
    assert (record["previous"], record["new"], record["edited_by"]) == ("# Original", "# Edited once", "teacher@seeds.org")


@pytest.mark.asyncio
async def test_verify_job_appends_a_second_record_on_a_repeat_verification(repo, monkeypatch, db):
    monkeypatch.setattr(TextbookRemediationService, "compile_verified", staticmethod(lambda markdown, out_dir: (None, None, None)))
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"remediated": "https://blob/remediated.md"}, {})
    job = await repo.update_draft(job.job_id, "# Edited once", "https://blob/draft.md")
    blob = _StubBlob({"https://blob/remediated.md": b"# Original"})

    job = await TextbookRemediationService(db, blob).verify_job(job, title="Title", verified_by="reviewer@seeds.org", edited_by="teacher@seeds.org")
    job = await repo.update_draft(job.job_id, "# Edited twice", "https://blob/draft.md")
    job = await TextbookRemediationService(db, blob).verify_job(job, title="Title", verified_by="reviewer@seeds.org", edited_by="teacher@seeds.org")

    lines = await repo.list_edits(job.job_id)
    assert len(lines) == 2
    assert (lines[1]["previous"], lines[1]["new"]) == ("# Original", "# Edited twice")


async def test_ensure_indexes_covers_jobs_and_edits():
    db = AsyncMongoMockClient()["test_seeds"]

    await TextbookRemediationRepository.ensure_indexes(db)

    assert "status_1_deleted_at_1_created_at_1" in await db[TextbookRemediationRepository.COLLECTION_NAME].index_information()
    assert "job_id_1_timestamp_1" in await db[TextbookRemediationRepository.EDITS_COLLECTION_NAME].index_information()


@pytest.mark.asyncio
async def test_verify_job_stores_the_word_swaps_on_the_edit_record(repo, monkeypatch, db):
    monkeypatch.setattr(TextbookRemediationService, "compile_verified", staticmethod(lambda markdown, out_dir: (None, None, None)))
    created = await _create(repo)
    job = await repo.record_artifacts(created.job_id, {"remediated": "https://blob/remediated.md"}, {})
    job = await repo.update_draft(job.job_id, "এই কণা ছোট\nশেষ এক", "https://blob/draft.md")
    blob = _StubBlob({"https://blob/remediated.md": "এই কপা ছোট\nশেষ এক".encode()})

    await TextbookRemediationService(db, blob).verify_job(job, title="T", verified_by="r@seeds.org", edited_by="teacher@seeds.org")

    (record,) = await repo.list_edits(job.job_id)
    assert record["changes"] == [{"wrong": "কপা", "right": "কণা"}]


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture(autouse=True)
def _telemetry():
    configure_telemetry(Settings(secret_key="test-secret-key-for-tests-32chars!!"))


async def _seed_volunteer(mock_db, tenant_id: str = "tenant-a") -> str:
    repo = UserRepository(mock_db)
    user = await repo.create(
        UserCreate(
            role=UserRole.TEXTBOOK_REMEDIATION_VOLUNTEER,
            name="Vol One",
            email="vol@example.com",
            hashed_password=await hash_password("password123"),
            tenant_id=tenant_id,
        )
    )
    return str(user.id)


async def _seed_job(mock_db, tenant_id: str = "tenant-a"):
    repo = TextbookRemediationRepository(mock_db)
    return await repo.create(
        job_id=ObjectId(), tenant_id=tenant_id, source_name="b.pdf",
        source_url="https://blob/b.pdf", language="en",
    )


class TestVolunteerCreate:
    def test_request_rejects_bad_id(self):
        with pytest.raises(PydanticValidationError):
            AssignJobRequest(volunteer_id="bad")

    def test_request_rejects_empty(self):
        with pytest.raises(PydanticValidationError):
            AssignJobRequest(volunteer_id="")

    def test_volunteer_request_needs_email(self):
        with pytest.raises(PydanticValidationError):
            VolunteerCreateRequest(name="V", password="password123")


class TestVolunteerFlow:
    async def test_register_login_assign(self, mock_db):
        service = VolunteerService(mock_db)
        user = await service.register_volunteer(
            "tenant-a", VolunteerCreateRequest(name="V", email="v@example.com", password="password123")
        )
        assert user.tenant_id == "tenant-a"
        assert user.school_id is None
        result = await AuthService(mock_db).login_unified(identifier="v@example.com", password="password123", is_email=True)
        assert result["user"]["role"] == "textbook_remediation_volunteer"

    async def test_list_volunteers_is_tenant_scoped(self, mock_db):
        service = VolunteerService(mock_db)
        await service.register_volunteer(
            "tenant-a", VolunteerCreateRequest(name="A", email="a@example.com", password="password123")
        )
        await service.register_volunteer(
            "tenant-b", VolunteerCreateRequest(name="B", email="b@example.com", password="password123")
        )
        assert [u.email for u in await service.list_volunteers("tenant-a")] == ["a@example.com"]

    async def test_assign_and_list(self, mock_db):
        vid = await _seed_volunteer(mock_db)
        job = await _seed_job(mock_db)
        updated = await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid)
        assert updated.assigned_to == vid
        repo = TextbookRemediationRepository(mock_db)
        jobs = await repo.list_jobs("tenant-a", assigned_to=vid)
        assert [j.job_id for j in jobs] == [job.job_id]
        jobs_all = await repo.list_jobs("tenant-a")
        assert len(jobs_all) == 1

    async def test_assign_rejects_other_tenant_volunteer(self, mock_db):
        vid = await _seed_volunteer(mock_db, tenant_id="tenant-b")
        job = await _seed_job(mock_db, tenant_id="tenant-a")
        with pytest.raises(ValidationError):
            await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid)

    async def test_delete_volunteer_keeps_jobs(self, mock_db):
        vid = await _seed_volunteer(mock_db)
        job = await _seed_job(mock_db)
        await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid)
        await UserRepository(mock_db).delete(vid)
        repo = TextbookRemediationRepository(mock_db)
        assert await repo.get("tenant-a", job.job_id) is not None


@pytest.mark.asyncio
async def test_postman_volunteer_uploads_and_tenant_assigns(db):
    blob = _StubBlob()
    tenant = {"tenant_id": "tenant-a", "sub": "tenant-1", "role": "tenant"}
    service = TextbookRemediationService(db, blob)
    created = await service.create(
        "tenant-a",
        file=_StubUpload(b"%PDF-1.7 body"),
        payload=CreateJobRequest(language="en", target_language=""),
    )
    vol = await UserRepository(db).create(
        UserCreate(
            role=UserRole.TEXTBOOK_REMEDIATION_VOLUNTEER, name="Postman Vol",
            email="postman-vol@example.com", hashed_password="x", tenant_id="tenant-a",
        )
    )
    assert vol.tenant_id == "tenant-a"
    assert vol.school_id is None
    assert await require_remediation_access(
        user={"role": "textbook_remediation_volunteer"}
    ) == {"role": "textbook_remediation_volunteer"}
    assigned = await assign_remediation_job(
        created.job_id, AssignJobRequest(volunteer_id=str(vol.id)), user=tenant, service=service,
    )
    assert assigned.assigned_to == str(vol.id)


@pytest.mark.asyncio
async def test_volunteer_sees_only_assigned_jobs(mock_db):
    vid = await _seed_volunteer(mock_db)
    mine = await _seed_job(mock_db)
    other = await _seed_job(mock_db)
    await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", mine.job_id, vid)
    blob = _StubBlob()
    book_service = TextbookBookService(mock_db, blob)
    remediation_service = TextbookRemediationService(mock_db, blob)
    volunteer = {"tenant_id": "tenant-a", "sub": vid, "role": "textbook_remediation_volunteer"}
    tenant = {"tenant_id": "tenant-a", "sub": "tenant-1", "role": "tenant"}

    listed = await list_remediation_jobs(limit=20, user=volunteer, service=book_service)
    assert [j.job_id for j in listed.jobs] == [mine.job_id]
    assert (await get_remediation_job(mine.job_id, user=volunteer, service=remediation_service)).job_id == mine.job_id
    with pytest.raises(NotFoundError):
        await get_remediation_job(other.job_id, user=volunteer, service=remediation_service)

    listed_all = await list_remediation_jobs(limit=20, user=tenant, service=book_service)
    assert {j.job_id for j in listed_all.jobs} == {mine.job_id, other.job_id}


async def _seed_volunteer_with_email(mock_db, email: str, tenant_id: str = "tenant-a") -> str:
    user = await UserRepository(mock_db).create(
        UserCreate(
            role=UserRole.TEXTBOOK_REMEDIATION_VOLUNTEER, name="Vol",
            email=email, hashed_password=await hash_password("password123"), tenant_id=tenant_id,
        )
    )
    return str(user.id)


@pytest.mark.asyncio
async def test_assign_rejects_steal_without_force(mock_db):
    from app.platform.error_handling import ConflictError
    vid1 = await _seed_volunteer(mock_db)
    vid2 = await _seed_volunteer_with_email(mock_db, "vol2@example.com")
    job = await _seed_job(mock_db)
    await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid1)
    with pytest.raises(ConflictError):
        await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid2)


@pytest.mark.asyncio
async def test_assign_allows_reassign_with_force(mock_db):
    vid1 = await _seed_volunteer(mock_db)
    vid2 = await _seed_volunteer_with_email(mock_db, "vol2@example.com")
    job = await _seed_job(mock_db)
    await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid1)
    updated = await TextbookRemediationService(mock_db, _StubBlob()).assign_job("tenant-a", job.job_id, vid2, force=True)
    assert updated.assigned_to == vid2


@pytest.mark.asyncio
async def test_braille_rejects_missing_other_tenant_and_unverified_jobs(db, repo):
    created = await _create(repo)
    await repo.update_draft(created.job_id, "# Title")
    service = TextbookRemediationService(db, _StubBlob())

    with pytest.raises(NotFoundError):
        await service.braille({"tenant_id": "tenant-a"}, str(ObjectId()))
    with pytest.raises(NotFoundError):
        await service.braille({"tenant_id": "tenant-b"}, created.job_id)
    with pytest.raises(ValidationError, match="verified"):
        await service.braille({"tenant_id": "tenant-a"}, created.job_id)


@pytest.mark.asyncio
async def test_braille_uploads_brf_and_report_under_the_braille_path(db, repo, monkeypatch):
    from app.models.remediation_job import ArtifactName
    from app.remediation.braille import BrailleCounts, BrailleReport, BrailleWarning
    from app.services import textbook_remediation as remediation_service

    seen = {}
    report = BrailleReport(
        table="t",
        counts=BrailleCounts(tables=1),
        warnings=[BrailleWarning(type="table", detail="d", confidence="medium")],
        needs_review=True,
    )

    def _fake_build(markdown, language):
        seen.update(markdown=markdown, language=language)
        return "BRF", report

    monkeypatch.setattr(remediation_service, "build_braille", _fake_build)
    created = await _create(repo)
    await repo.update_draft(created.job_id, "# Title")
    await repo.mark_verified(created.job_id, verified_by="reviewer@seeds.org", title="Title", accuracy=score_edit("", "# Title"))
    blob = _StubBlob()

    updated = await TextbookRemediationService(db, blob).braille({"tenant_id": "tenant-a"}, created.job_id)

    assert seen == {"markdown": "# Title", "language": "kn"}
    assert blob.uploaded[f"textbook-remediation/{created.job_id}/braille/remediated.brf"] == b"BRF"
    uploaded = json.loads(blob.uploaded[f"textbook-remediation/{created.job_id}/braille/remediated.braille.json"])
    assert uploaded["needs_review"] is True
    assert set(updated.artifacts) >= {ArtifactName.BRF, ArtifactName.BRAILLE_REPORT}
    assert updated.counts["braille_warnings"] == 1


@pytest.mark.asyncio
async def test_braille_reads_the_remediated_artifact_when_there_is_no_draft(db, repo, monkeypatch):
    from app.models.remediation_job import ArtifactName
    from app.services import textbook_remediation as remediation_service

    seen = {}

    def _fake_build(markdown, language):
        seen["markdown"] = markdown
        raise RuntimeError("table missing")

    monkeypatch.setattr(remediation_service, "build_braille", _fake_build)
    created = await _create(repo)
    await repo.record_artifacts(created.job_id, {ArtifactName.REMEDIATED: "https://blob/r.md"}, {})
    await repo.mark_verified(created.job_id, verified_by="reviewer@seeds.org", title="Title", accuracy=score_edit("", "# Title"))
    service = TextbookRemediationService(db, _StubBlob({"https://blob/r.md": b"# From artifact"}))

    with pytest.raises(RuntimeError, match="table missing"):
        await service.braille({"tenant_id": "tenant-a"}, created.job_id)

    assert seen["markdown"] == "# From artifact"
