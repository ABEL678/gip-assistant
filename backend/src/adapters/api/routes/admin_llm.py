"""Админка LLM (6.14c-d): статус, переключение, настройки провайдеров.

Все эндпоинты — под `get_current_user` (первые защищённые бизнес-роуты).
Plaintext API-ключ никогда не возвращается: только `api_key_last4`.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from backend.src.adapters.api.dependencies import (
    LLMProviderDep,
    LLMSettingsServiceDep,
    get_current_user,
)
from backend.src.application.dto.admin_llm import (
    LLMSettingsCreate,
    LLMSettingsRead,
    LLMSettingsUpdate,
    LLMStatusRead,
    LLMSwitchRequest,
)
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.value_objects.enums import LLMProvider

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/admin/llm",
    tags=["admin-llm"],
    dependencies=[Depends(get_current_user)],
)

_OPENAI_COMPATIBLE_NEEDS_BASE_URL = (
    "Для провайдера openai_compatible обязателен base_url"
)


def _to_read(settings_row: LLMSettings) -> LLMSettingsRead:
    return LLMSettingsRead.model_validate(settings_row, from_attributes=True)


def _require_base_url(provider: LLMProvider, base_url: str | None) -> None:
    """openai_compatible без base_url работать не может (400, не 500)."""
    if provider is LLMProvider.OPENAI_COMPATIBLE and not base_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_OPENAI_COMPATIBLE_NEEDS_BASE_URL,
        )


# ---------- Статус и переключение ----------


@router.get(
    "/status",
    response_model=LLMStatusRead,
    summary="Статус активного LLM-провайдера",
)
async def get_llm_status(
    llm_provider: LLMProviderDep,
    settings_service: LLMSettingsServiceDep,
) -> LLMStatusRead:
    active = await settings_service.get_active()
    healthy = await llm_provider.health_check()

    if active is None:
        return LLMStatusRead(healthy=healthy)

    return LLMStatusRead(
        provider=active.provider,
        model_name=active.model_name,
        is_active=active.is_active,
        updated_at=active.updated_at,
        healthy=healthy,
    )


@router.post(
    "/switch",
    response_model=LLMSettingsRead,
    summary="Сделать настройку активной (сброс кэша адаптера)",
)
async def switch_llm_provider(
    payload: LLMSwitchRequest,
    llm_provider: LLMProviderDep,
    settings_service: LLMSettingsServiceDep,
) -> LLMSettingsRead:
    try:
        activated = await settings_service.activate(payload.settings_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err

    # Смена провайдера — без перезапуска backend: сбрасываем кэш клиентов.
    await llm_provider.invalidate()
    logger.info("llm_provider_switched settings_id=%s", activated.id)
    return _to_read(activated)


# ---------- Провайдеры и настройки ----------


@router.get(
    "/providers",
    response_model=list[LLMSettingsRead],
    summary="Все настройки LLM-провайдеров",
)
async def list_llm_providers(
    settings_service: LLMSettingsServiceDep,
) -> list[LLMSettingsRead]:
    rows = await settings_service.list_all()
    return [_to_read(row) for row in rows]


@router.get(
    "/settings",
    response_model=list[LLMSettingsRead],
    summary="Список настроек LLM",
)
async def list_llm_settings(
    settings_service: LLMSettingsServiceDep,
) -> list[LLMSettingsRead]:
    rows = await settings_service.list_all()
    return [_to_read(row) for row in rows]


@router.get(
    "/settings/{settings_id}",
    response_model=LLMSettingsRead,
    summary="Настройка LLM по ID",
)
async def get_llm_settings(
    settings_id: UUID,
    settings_service: LLMSettingsServiceDep,
) -> LLMSettingsRead:
    found = await settings_service.get(settings_id)
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Настройки LLM {settings_id} не найдены",
        )
    return _to_read(found)


@router.post(
    "/settings",
    response_model=LLMSettingsRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать настройку LLM (api_key шифруется)",
)
async def create_llm_settings(
    payload: LLMSettingsCreate,
    settings_service: LLMSettingsServiceDep,
) -> LLMSettingsRead:
    _require_base_url(payload.provider, payload.base_url)
    try:
        created = await settings_service.create(
            provider=payload.provider,
            model_name=payload.model_name,
            base_url=payload.base_url,
            api_key=payload.api_key,
            params=payload.params,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return _to_read(created)


@router.put(
    "/settings/{settings_id}",
    response_model=LLMSettingsRead,
    summary="Обновить настройку LLM (пустой api_key — не менять ключ)",
)
async def update_llm_settings(
    settings_id: UUID,
    payload: LLMSettingsUpdate,
    settings_service: LLMSettingsServiceDep,
) -> LLMSettingsRead:
    # Пустой/отсутствующий api_key = «не менять ключ» (UI не показывает ключ).
    api_key = payload.api_key if payload.api_key and payload.api_key.strip() else None

    current = await settings_service.get(settings_id)
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Настройки LLM {settings_id} не найдены",
        )

    provider = payload.provider or current.provider
    base_url = payload.base_url if payload.base_url is not None else current.base_url
    _require_base_url(provider, base_url)

    try:
        updated = await settings_service.update(
            settings_id,
            provider=payload.provider,
            model_name=payload.model_name,
            base_url=payload.base_url,
            api_key=api_key,
            params=payload.params,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return _to_read(updated)
