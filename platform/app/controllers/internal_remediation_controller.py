from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends

from app.models.responses.remediation import ExportChapterResponse, ExportListResponse
from app.platform.auth.dependencies import oauth2_scheme
from app.platform.error_handling import UnauthorizedError
from app.platform.settings import get_settings
from app.services.textbook_remediation import (
    TextbookRemediationService,
    get_textbook_remediation_service,
)


def require_export_token(token: str | None = Depends(oauth2_scheme)) -> None:
    expected = get_settings().pedagogy_export_token

    if not expected or not token or not hmac.compare_digest(token.encode(), expected.encode()):
        raise UnauthorizedError()


router = APIRouter(
    prefix="/internal/remediation", tags=["Internal Remediation"], dependencies=[Depends(require_export_token)]
)


@router.get("/chapters", response_model=ExportListResponse, summary="List mapped chapters for the Pedagogy sync")
async def list_export_chapters(
    service: TextbookRemediationService = Depends(get_textbook_remediation_service),
) -> ExportListResponse:
    return await service.export_list()


@router.get("/chapters/{job_id}", response_model=ExportChapterResponse, summary="Export one chosen verified chapter")
async def get_export_chapter(
    job_id: str,
    service: TextbookRemediationService = Depends(get_textbook_remediation_service),
) -> ExportChapterResponse:
    return await service.export_chapter(job_id)
