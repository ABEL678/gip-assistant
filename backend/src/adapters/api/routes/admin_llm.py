"""Админка LLM (6.14c-d): статус, переключение, настройки провайдеров.

Все эндпоинты — под `get_current_user` (первые защищённые бизнес-роуты).
Plaintext API-ключ никогда не возвращается: только `api_key_last4`.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.src.adapters.api.dependencies import (
    LLMCallLogServiceDep,
    LLMProviderDep,
    LLMSettingsServiceDep,
    require_admin,
)
from backend.src.application.dto.admin_llm import (
    LLMCallLogPage,
    LLMCallLogRead,
    LLMSettingsCreate,
    LLMSettingsRead,
    LLMSettingsUpdate,
    LLMStatusRead,
    LLMSwitchRequest,
)
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.value_objects.enums import LLMCallOutcome

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/admin/llm",
    tags=["admin-llm"],
    dependencies=[Depends(require_admin)],
)


def _to_read(settings_row: LLMSettings) -> LLMSettingsRead:
    return LLMSettingsRead.model_validate(settings_row, from_attributes=True)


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


# ---------- Журнал вызовов LLM (T16) ----------


@router.get(
    "/calls",
    response_model=LLMCallLogPage,
    summary="Журнал вызовов LLM (метаданные, постранично)",
)
async def list_llm_calls(
    log_service: LLMCallLogServiceDep,
    project_id: UUID | None = None,
    outcome: LLMCallOutcome | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> LLMCallLogPage:
    page = await log_service.list_calls(
        project_id=project_id,
        outcome=outcome,
        limit=limit,
        offset=offset,
    )
    return LLMCallLogPage(
        items=[
            LLMCallLogRead.model_validate(e, from_attributes=True) for e in page.items
        ],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )
