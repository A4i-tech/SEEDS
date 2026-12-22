from __future__ import annotations

from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from omni_ingest.core.credentials import ModelChoice
from pydantic import SecretStr

from app.consumers.base_consumer import PermanentError
from app.models.model_config import ModelConfig, ModelTask
from app.models.remediation_job import JobModels
from app.platform.settings import get_settings

BYOK_KEY_MISSING = (
    "BYOK_ENCRYPTION_KEY is not set. Generate one with "
    "`python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"` "
    "and set it in the platform environment."
)
_TASK_ALIASES = {"drop_text_figures": ModelTask.OCR.value}


def byok_fernet() -> Fernet:
    if not (key := get_settings().byok_encryption_key):
        raise PermanentError(BYOK_KEY_MISSING)
    return Fernet(key.encode())


def _decrypt(fernet: Fernet, token: str) -> SecretStr:
    try:
        return SecretStr(fernet.decrypt(token.encode()).decode())
    except InvalidToken as exc:
        raise PermanentError(
            "A stored model API key cannot be decrypted. BYOK_ENCRYPTION_KEY changed or the key is corrupt. "
            "Re-enter the API key in the model configuration."
        ) from exc


class ConfigResolver:
    def __init__(self, config: ModelConfig) -> None:
        fernet = byok_fernet() if any(t.api_key_encrypted for t in config.tasks.values()) else None
        self._choices = {
            task.value: ModelChoice(
                model=t.model,
                engine=t.engine,
                api_key=_decrypt(fernet, t.api_key_encrypted) if t.api_key_encrypted else None,
                base_url=t.base_url,
            )
            for task, t in config.tasks.items()
        }
        self.models = {task.value: t.model for task, t in config.tasks.items() if t.model}

    def __call__(self, task: str, ctx: Any) -> ModelChoice | None:
        return self._choices.get(_TASK_ALIASES.get(task, task))

    def apply_to(self, models: JobModels) -> JobModels:
        return models.model_copy(update={k: v for k, v in self.models.items() if k in JobModels.model_fields})
