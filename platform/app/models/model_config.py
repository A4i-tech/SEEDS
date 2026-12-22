from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import PyObjectId


class ModelTask(StrEnum):
    OCR = "ocr"
    VERIFY = "verify"
    BLOCK_TREE = "block_tree"
    ALT_TEXT = "alt_text"
    TRANSLATION = "translation"
    EMBEDDING = "embedding"


class StoredTaskModel(BaseModel):
    engine: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key_encrypted: str | None = Field(default=None, repr=False)
    api_key_last4: str | None = None


class ModelConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    config_id: PyObjectId = Field(alias="_id")
    tenant_id: str
    language: str | None = None
    subject: str | None = None
    tasks: dict[ModelTask, StoredTaskModel] = Field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_doc(cls, doc: dict[str, object]) -> ModelConfig:
        return cls.model_validate(doc)
