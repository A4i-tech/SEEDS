from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.models.requests.glossary_requests import GlossaryTermCreateRequest
from app.models.responses.glossary import GlossaryStatusResponse, GlossaryTermResponse
from app.platform.auth.dependencies import get_db, require_tenant
from app.repositories.glossary_repository import GlossaryRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/glossary", tags=["Glossary"])


@router.post("", summary="Add a glossary term")
async def add_term(
    body: GlossaryTermCreateRequest,
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
    user: dict[str, Any] = Depends(require_tenant),
) -> GlossaryTermResponse:
    repo = GlossaryRepository(db)
    doc = await repo.add_term(body.source_term, body.target_lang, body.translated_term)
    return GlossaryTermResponse.from_doc(doc)


@router.get("", summary="List glossary terms, optionally filtered by target language")
async def list_terms(
    target_lang: str | None = None,
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
    user: dict[str, Any] = Depends(require_tenant),
) -> list[GlossaryTermResponse]:
    repo = GlossaryRepository(db)
    docs = await (repo.find_by_lang(target_lang) if target_lang else repo.find_all())
    return [GlossaryTermResponse.from_doc(doc) for doc in docs]


@router.delete("/{term_id}", summary="Delete a glossary term")
async def delete_term(
    term_id: str,
    db: AsyncDatabase = Depends(get_db),  # type: ignore[type-arg]
    user: dict[str, Any] = Depends(require_tenant),
) -> GlossaryStatusResponse:
    repo = GlossaryRepository(db)
    await repo.delete(term_id)
    return GlossaryStatusResponse(status="deleted")
