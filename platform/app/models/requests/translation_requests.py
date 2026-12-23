from __future__ import annotations

import logging
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

logger = logging.getLogger(__name__)

MAX_EXTRACT_TEXT_LENGTH = 5000


class TranslationUpdateRequest(BaseModel):
    lang: str
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ExtractItem(BaseModel):
    key: str
    text: str
    route: str = Field(max_length=2048)
    source_lang: str = "en"

    @field_validator("key")
    @classmethod
    def _key_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Key must not be blank.")
        return value


class ExtractRequest(BaseModel):
    site_id: str
    items: list[ExtractItem] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _skip_oversized_items(self) -> Self:
        kept: list[ExtractItem] = []
        for item in self.items:
            if len(item.text) > MAX_EXTRACT_TEXT_LENGTH:
                logger.warning(
                    "extract skipped oversized item site=%s route=%s key=%s length=%d",
                    self.site_id,
                    item.route,
                    item.key,
                    len(item.text),
                )
            else:
                kept.append(item)
        if not kept:
            raise ValueError("Items must not be empty.")
        self.items = kept
        return self


class TranslationApproveRequest(BaseModel):
    lang: str


class TranslationRejectRequest(BaseModel):
    lang: str
    reason: str = ""


class BulkApproveRequest(BaseModel):
    route: str | None = None
    lang: str | None = None


class RuleRequest(BaseModel):
    kind: Literal["exclusion", "override"]
    text: str = Field(min_length=1, max_length=5000)
    lang: str = Field(default="", max_length=32)
    translation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""

    @field_validator("text")
    @classmethod
    def _text_has_literal(cls, value: str) -> str:
        value = value.strip()
        if not value.strip("*?"):
            raise ValueError("Rule text needs plain text besides * and ?. Example: Dates or Grade ?.")
        return value

    @model_validator(mode="after")
    def _fields_match_kind(self) -> Self:
        if self.kind == "override" and not (self.lang and self.translation):
            raise ValueError("An override rule needs a language and a translation.")
        if self.kind == "exclusion" and (self.lang or self.translation):
            raise ValueError("An exclusion rule cannot have a language or a translation. Clear both, or change the type to Override.")
        return self
