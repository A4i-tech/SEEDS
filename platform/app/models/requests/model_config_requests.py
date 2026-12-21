from __future__ import annotations

import ipaddress
from typing import Annotated

from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.model_config import ModelTask
from app.services.textbook_upload_validation import validate_language

_Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


def normalize_subject(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    return value or None


class TaskModelInput(BaseModel):
    engine: _Name | None = None
    model: _Name | None = None
    base_url: HttpUrl | None = None
    api_key: SecretStr | None = Field(None, max_length=512)

    @field_validator("api_key")
    @classmethod
    def _api_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("The API key is empty. Enter the key, or leave it out to keep the stored key.")
        return SecretStr(raw)

    @field_validator("base_url")
    @classmethod
    def _public_https(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is None:
            return value
        if value.scheme != "https":
            raise ValueError("The base URL must start with https://.")
        host = (value.host or "").strip("[]").lower().rstrip(".")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("The base URL must use a host name, not an IP address.")
        if host == "localhost" or host.endswith(".localhost"):
            raise ValueError("The base URL must point to a public host. Localhost is not allowed.")
        return value


class ModelConfigUpdate(BaseModel):
    tasks: dict[ModelTask, TaskModelInput]

    @field_validator("tasks")
    @classmethod
    def _not_empty(cls, value: dict[ModelTask, TaskModelInput]) -> dict[ModelTask, TaskModelInput]:
        if not value:
            raise ValueError("Set at least one task model. To remove all of them, delete the configuration.")
        return value


class ModelConfigCreate(ModelConfigUpdate):
    language: str | None = None
    subject: str | None = Field(None, max_length=100)

    @field_validator("language")
    @classmethod
    def _language(cls, value: str | None) -> str | None:
        if value is not None:
            validate_language(value)
        return value

    @field_validator("subject")
    @classmethod
    def _subject(cls, value: str | None) -> str | None:
        return normalize_subject(value)

    @model_validator(mode="after")
    def _has_scope(self) -> ModelConfigCreate:
        if self.language is None and self.subject is None:
            raise ValueError("Set a language, a subject, or both.")
        return self
