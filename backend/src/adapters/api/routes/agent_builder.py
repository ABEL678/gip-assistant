"""BFF раздела «Агенты»: `/api/agent-builder/*` → К7 СОД.

Под существующими `get_current_user` + проверкой доступа к проекту
(`enforce_ownership` по `project_id` пути) + ролевым гейтом (`ROLE_GUARD`).
Проект и инициатор подставляет сервер: `project_external_id` — из привязки
`SOD_AGENT_BUILDER_PROJECT_MAP`, `actor_external_id` = id текущего
пользователя, `on_behalf_of` — email/имя. Сервисный токен СОД в ответы не
попадает (адаптер его не возвращает). Проксирование — только на методы
`AgentBuilderPort` (фиксированный whitelist путей К7 в клиенте).

Коды ошибок (маппинг в `adapters/api/errors.py`): 401/403 СОД → 403,
404 → 404, 422 → 422 с `issues`, 409 → 409, таймаут → 504, недоступность
или выключенная интеграция → 503; проект без привязки → 409
`project_not_bound` без сетевого вызова.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Response, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    AgentBuilderServiceDep,
    CurrentUserDep,
)
from backend.src.application.dto.agent_builder import (
    AgentBuilderCancelRequest,
    AgentBuilderErrorResponse,
    AgentBuilderEventsResponse,
    AgentBuilderGraphCreateRequest,
    AgentBuilderGraphListResponse,
    AgentBuilderGraphResponse,
    AgentBuilderGraphUpdateRequest,
    AgentBuilderMetaResponse,
    AgentBuilderResumeRequest,
    AgentBuilderRunCreateRequest,
    AgentBuilderRunListResponse,
    AgentBuilderRunResponse,
    AgentBuilderTemplateListResponse,
    AgentBuilderTraceResponse,
    AgentBuilderValidateRequest,
    AgentBuilderValidateResponse,
)

_IDEMPOTENCY_KEY_MAX = 100

router = APIRouter(
    prefix="/api/agent-builder",
    tags=["agent-builder"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
    responses={
        401: {"description": "Требуется аутентификация GIP"},
        403: {"description": "Нет прав/доступа", "model": AgentBuilderErrorResponse},
        404: {"description": "Объект не найден", "model": AgentBuilderErrorResponse},
        409: {"description": "Конфликт состояния", "model": AgentBuilderErrorResponse},
        422: {"description": "Ошибка валидации", "model": AgentBuilderErrorResponse},
        503: {"description": "СОД недоступен/интеграция выключена"},
        504: {"description": "Таймаут СОД"},
    },
)


@router.get(
    "/meta",
    response_model=AgentBuilderMetaResponse,
    summary="Доступность раздела «Агенты» (флаг интеграции)",
)
async def get_meta(service: AgentBuilderServiceDep) -> AgentBuilderMetaResponse:
    return AgentBuilderMetaResponse(enabled=service.enabled)


@router.get(
    "/projects/{project_id}/graphs",
    response_model=AgentBuilderGraphListResponse,
    summary="Графы компании СОД (доступно проекту GIP)",
)
async def list_graphs(
    project_id: UUID, service: AgentBuilderServiceDep
) -> dict[str, Any]:
    return (await service.list_graphs()).to_dict()


@router.post(
    "/projects/{project_id}/graphs",
    response_model=AgentBuilderGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать граф в СОД (agent:write)",
)
async def create_graph(
    project_id: UUID,
    payload: AgentBuilderGraphCreateRequest,
    service: AgentBuilderServiceDep,
) -> dict[str, Any]:
    body = payload.model_dump(exclude_none=True)
    return (await service.create_graph(body)).to_dict()


@router.get(
    "/projects/{project_id}/graphs/{graph_id}",
    response_model=AgentBuilderGraphResponse,
    summary="Граф СОД с текущей/указанной версией",
)
async def get_graph(
    project_id: UUID,
    graph_id: str,
    service: AgentBuilderServiceDep,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    return (await service.get_graph(graph_id, version)).to_dict()


@router.put(
    "/projects/{project_id}/graphs/{graph_id}",
    response_model=AgentBuilderGraphResponse,
    summary="Сохранить новую версию графа (base_version)",
)
async def update_graph(
    project_id: UUID,
    graph_id: str,
    payload: AgentBuilderGraphUpdateRequest,
    service: AgentBuilderServiceDep,
) -> dict[str, Any]:
    body = payload.model_dump()
    return (await service.update_graph(graph_id, body)).to_dict()


@router.get(
    "/projects/{project_id}/templates",
    response_model=AgentBuilderTemplateListResponse,
    summary="Встроенные шаблоны графов СОД",
)
async def list_templates(
    project_id: UUID, service: AgentBuilderServiceDep
) -> dict[str, Any]:
    return (await service.list_templates()).to_dict()


@router.post(
    "/projects/{project_id}/validate",
    response_model=AgentBuilderValidateResponse,
    summary="Валидация графа в СОД без сохранения (agent:write)",
)
async def validate_graph(
    project_id: UUID,
    payload: AgentBuilderValidateRequest,
    service: AgentBuilderServiceDep,
) -> dict[str, Any]:
    return (await service.validate_graph(payload.model_dump())).to_dict()


@router.post(
    "/projects/{project_id}/runs",
    response_model=AgentBuilderRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Запустить агента (контекст проекта и инициатора — серверный)",
)
async def create_run(
    project_id: UUID,
    payload: AgentBuilderRunCreateRequest,
    current_user: CurrentUserDep,
    service: AgentBuilderServiceDep,
    response: Response,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key")
    ] = None,
) -> dict[str, Any]:
    key = (idempotency_key or "").strip()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Требуется заголовок Idempotency-Key",
        )
    if len(key) > _IDEMPOTENCY_KEY_MAX:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key длиннее 100 символов",
        )
    result = await service.create_run(project_id, current_user, payload, key)
    response.status_code = (
        result.http_status if result.http_status in (200, 201) else 201
    )
    return result.to_dict()


@router.get(
    "/projects/{project_id}/runs",
    response_model=AgentBuilderRunListResponse,
    summary="Запуски проекта GIP (фильтр по контексту запуска)",
)
async def list_runs(
    project_id: UUID,
    service: AgentBuilderServiceDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    graph: str | None = None,
) -> dict[str, Any]:
    result = await service.list_runs(project_id, status_filter, graph)
    return result.to_dict()


@router.get(
    "/projects/{project_id}/runs/{run_id}",
    response_model=AgentBuilderRunResponse,
    summary="Статус и детали запуска (только своего проекта)",
)
async def get_run(
    project_id: UUID, run_id: str, service: AgentBuilderServiceDep
) -> dict[str, Any]:
    return (await service.get_run(project_id, run_id)).to_dict()


@router.get(
    "/projects/{project_id}/runs/{run_id}/events",
    response_model=AgentBuilderEventsResponse,
    summary="События запуска порциями с курсором after_seq",
)
async def list_run_events(
    project_id: UUID,
    run_id: str,
    service: AgentBuilderServiceDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    result = await service.list_run_events(project_id, run_id, after_seq)
    return result.to_dict()


@router.get(
    "/projects/{project_id}/runs/{run_id}/trace",
    response_model=AgentBuilderTraceResponse,
    summary="Трасса запуска (спаны/события/итог, маскировано СОД)",
)
async def get_run_trace(
    project_id: UUID, run_id: str, service: AgentBuilderServiceDep
) -> dict[str, Any]:
    return (await service.get_run_trace(project_id, run_id)).to_dict()


@router.post(
    "/projects/{project_id}/runs/{run_id}/cancel",
    response_model=AgentBuilderRunResponse,
    summary="Отменить активный запуск (agent:run)",
)
async def cancel_run(
    project_id: UUID,
    run_id: str,
    current_user: CurrentUserDep,
    service: AgentBuilderServiceDep,
    _payload: AgentBuilderCancelRequest | None = None,
) -> dict[str, Any]:
    return (await service.cancel_run(project_id, run_id, current_user)).to_dict()


@router.post(
    "/projects/{project_id}/runs/{run_id}/resume",
    response_model=AgentBuilderRunResponse,
    summary="Решение HITL: approve/reject/edit (agent:resume)",
)
async def resume_run(
    project_id: UUID,
    run_id: str,
    payload: AgentBuilderResumeRequest,
    current_user: CurrentUserDep,
    service: AgentBuilderServiceDep,
) -> dict[str, Any]:
    return (
        await service.resume_run(project_id, run_id, current_user, payload)
    ).to_dict()
