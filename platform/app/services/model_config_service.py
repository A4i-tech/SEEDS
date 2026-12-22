from __future__ import annotations

from cryptography.fernet import Fernet
from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.consumers.base_consumer import PermanentError
from app.models.model_config import ModelConfig, ModelTask, StoredTaskModel
from app.models.remediation_job import AUTO_LANGUAGES
from app.models.requests.model_config_requests import (
    ModelConfigCreate,
    ModelConfigUpdate,
    TaskModelInput,
)
from app.models.responses.model_config import ModelConfigListResponse, ModelConfigResponse
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.remediation.model_resolver import ConfigResolver, byok_fernet
from app.repositories.model_config_repository import ModelConfigRepository


def _fernet() -> Fernet:
    try:
        return byok_fernet()
    except PermanentError as exc:
        raise ConfigurationError(str(exc)) from exc


def pick_config(candidates: list[ModelConfig], language: str | None, subject: str | None) -> ModelConfig | None:
    def rank(c: ModelConfig) -> int:
        return (2 if c.subject == subject and subject else 0) + (1 if c.language == language and language else 0)

    return max(candidates, key=rank, default=None)


class ModelConfigService:
    def __init__(self, db: AsyncDatabase) -> None:
        self._repo = ModelConfigRepository(db)

    async def list_configs(self, tenant_id: str) -> ModelConfigListResponse:
        return ModelConfigListResponse(items=[ModelConfigResponse.from_config(c) for c in await self._repo.list_for_tenant(tenant_id)])

    async def create(self, tenant_id: str, payload: ModelConfigCreate) -> ModelConfigResponse:
        tasks = self._store(payload.tasks, {})
        try:
            config = await self._repo.create(tenant_id, payload.language, payload.subject, tasks)
        except DuplicateKeyError as exc:
            raise ConflictError("Model configuration for this language and subject") from exc
        return ModelConfigResponse.from_config(config)

    async def update(self, tenant_id: str, config_id: str, payload: ModelConfigUpdate) -> ModelConfigResponse:
        existing = await self._require(tenant_id, config_id)
        config = await self._repo.replace_tasks(tenant_id, config_id, self._store(payload.tasks, existing.tasks))
        if config is None:
            raise NotFoundError("Model configuration", config_id)
        return ModelConfigResponse.from_config(config)

    async def delete(self, tenant_id: str, config_id: str) -> None:
        if not await self._repo.delete(tenant_id, config_id):
            raise NotFoundError("Model configuration", config_id)

    async def resolver_for(self, tenant_id: str, language: str, subject: str | None) -> ConfigResolver | None:
        language = None if language.lower() in AUTO_LANGUAGES else language
        config = pick_config(await self._repo.candidates(tenant_id, language, subject), language, subject)
        return ConfigResolver(config) if config else None

    async def _require(self, tenant_id: str, config_id: str) -> ModelConfig:
        config = await self._repo.get(tenant_id, config_id)
        if config is None:
            raise NotFoundError("Model configuration", config_id)
        return config

    @staticmethod
    def _store(
        inputs: dict[ModelTask, TaskModelInput], previous: dict[ModelTask, StoredTaskModel]
    ) -> dict[ModelTask, StoredTaskModel]:
        stored: dict[ModelTask, StoredTaskModel] = {}
        for task, item in inputs.items():
            kept = previous.get(task)
            if item.api_key is not None:
                raw = item.api_key.get_secret_value()
                encrypted, last4 = _fernet().encrypt(raw.encode()).decode(), raw[-4:] if len(raw) >= 20 else None
            else:
                encrypted, last4 = (kept.api_key_encrypted, kept.api_key_last4) if kept else (None, None)
            base_url = str(item.base_url) if item.base_url else None
            if base_url and encrypted is None:
                raise ValidationError(
                    f"Task {task.value} sets base_url without an API key. Add an api_key, or remove base_url."
                )
            if base_url and item.api_key is None and kept and base_url != kept.base_url:
                raise ValidationError(
                    f"Task {task.value} changes base_url. Enter a new API key, because the stored key must not be sent to a new URL."
                )
            stored[task] = StoredTaskModel(
                engine=item.engine, model=item.model, base_url=base_url, api_key_encrypted=encrypted, api_key_last4=last4
            )
        return stored


def get_model_config_service(db: AsyncDatabase = Depends(get_db)) -> ModelConfigService:
    return ModelConfigService(db)
