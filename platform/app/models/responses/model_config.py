from __future__ import annotations

from pydantic import BaseModel

from app.models.model_config import ModelConfig, ModelTask


class TaskModelResponse(BaseModel):
    engine: str | None
    model: str | None
    base_url: str | None
    api_key_masked: str | None


class ModelConfigResponse(BaseModel):
    config_id: str
    language: str | None
    subject: str | None
    tasks: dict[ModelTask, TaskModelResponse]
    created_at: str
    updated_at: str

    @classmethod
    def from_config(cls, config: ModelConfig) -> ModelConfigResponse:
        return cls(
            config_id=config.config_id,
            language=config.language,
            subject=config.subject,
            tasks={
                task: TaskModelResponse(
                    engine=t.engine,
                    model=t.model,
                    base_url=t.base_url,
                    api_key_masked=f"****{t.api_key_last4}" if t.api_key_last4 else None,
                )
                for task, t in config.tasks.items()
            },
            created_at=config.created_at,
            updated_at=config.updated_at,
        )


class ModelConfigListResponse(BaseModel):
    items: list[ModelConfigResponse]
