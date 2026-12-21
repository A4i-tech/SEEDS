from __future__ import annotations

from fastapi import APIRouter, Depends

from app.controllers.textbook_remediation_controller import require_remediation_access
from app.models.requests.model_config_requests import ModelConfigCreate, ModelConfigUpdate
from app.models.responses.model_config import ModelConfigListResponse, ModelConfigResponse
from app.services.model_config_service import ModelConfigService, get_model_config_service

router = APIRouter(prefix="/textbook-remediation/model-configs", tags=["Textbook Remediation"])


@router.post("", status_code=201, response_model=ModelConfigResponse, summary="Create a model configuration for a language and subject")
async def create_model_config(
    payload: ModelConfigCreate,
    user: dict[str, object] = Depends(require_remediation_access),
    service: ModelConfigService = Depends(get_model_config_service),
) -> ModelConfigResponse:
    return await service.create(str(user["tenant_id"]), payload)


@router.get("", response_model=ModelConfigListResponse, summary="List model configurations of the tenant")
async def list_model_configs(
    user: dict[str, object] = Depends(require_remediation_access),
    service: ModelConfigService = Depends(get_model_config_service),
) -> ModelConfigListResponse:
    return await service.list_configs(str(user["tenant_id"]))


@router.put("/{config_id}", response_model=ModelConfigResponse, summary="Replace the task models of a configuration")
async def update_model_config(
    config_id: str,
    payload: ModelConfigUpdate,
    user: dict[str, object] = Depends(require_remediation_access),
    service: ModelConfigService = Depends(get_model_config_service),
) -> ModelConfigResponse:
    return await service.update(str(user["tenant_id"]), config_id, payload)


@router.delete("/{config_id}", status_code=204, summary="Delete a model configuration")
async def delete_model_config(
    config_id: str,
    user: dict[str, object] = Depends(require_remediation_access),
    service: ModelConfigService = Depends(get_model_config_service),
) -> None:
    await service.delete(str(user["tenant_id"]), config_id)
