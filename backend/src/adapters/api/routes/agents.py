"""Роуты агентов (6.12e, G-B05): агент RFI — ручной запуск, просрочка, журнал.

POST /api/agents/rfi/run       — запуск анализа: предложение эскалации
                                 (с G-B05 НЕ меняет rfi_state; см. contract)
GET  /api/agents/rfi/overdue   — текущая просрочка (проекция агента)
GET  /api/agents/rfi/log       — журнал AgentLog

Проектные роуты предложений эскалации (подтверждение/отклонение/список) —
`routes/agent_proposals.py`:
  /api/projects/{project_id}/agents/rfi/{run,proposals,proposals/confirm,
  proposals/reject}

Все эндпоинты — под `get_current_user` (без Bearer → 401).
Планировщика нет: только ручной запуск (решение владельца — после вехи 6).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    RfiAgentServiceDep,
)
from backend.src.application.dto.agent import (
    AgentLogRead,
    RfiAgentRunRead,
    RfiEscalationItemRead,
    RfiOverdueRead,
)
from backend.src.domain.services.rfi_agent_service import RfiAgentService

router = APIRouter(
    prefix="/api/agents",
    tags=["agents"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.post(
    "/rfi/run",
    response_model=RfiAgentRunRead,
    summary="Запустить агент RFI (эскалация просроченных)",
)
async def run_rfi_agent(
    project_id: Annotated[UUID, Query(description="Проект-периметр агента")],
    service: RfiAgentServiceDep,
    current_user: CurrentUserDep,
) -> RfiAgentRunRead:
    try:
        result = await service.run(
            project_id=project_id,
            actor_user_id=current_user.id,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err

    return RfiAgentRunRead(
        project_id=result.project_id,
        agent_name=RfiAgentService.AGENT_NAME,
        checked=result.checked,
        status=result.status,
        proposal_id=result.proposal_id,
        items=[
            RfiEscalationItemRead.model_validate(item, from_attributes=True)
            for item in result.items
        ],
        # Устаревшие поля: запуск больше не мутирует RFI — всегда пусты.
        escalated=[],
        failed=[],
        log_id=result.log_id,
    )


@router.get(
    "/rfi/overdue",
    response_model=list[RfiOverdueRead],
    summary="Просроченные RFI (проекция агента)",
)
async def list_rfi_overdue(
    project_id: Annotated[UUID, Query(description="Проект-периметр агента")],
    service: RfiAgentServiceDep,
) -> list[RfiOverdueRead]:
    try:
        rfis = await service.list_overdue(project_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return [
        RfiOverdueRead.model_validate(rfi, from_attributes=True)
        for rfi in rfis
    ]


@router.get(
    "/rfi/log",
    response_model=list[AgentLogRead],
    summary="Журнал действий агента RFI",
)
async def list_agent_log(
    service: RfiAgentServiceDep,
    current_user: CurrentUserDep,
    project_id: Annotated[
        UUID | None, Query(description="Проект (по умолчанию — все)")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AgentLogRead]:
    """Журнал агента: с `project_id` — проект (гвард уже проверил доступ),
    без него — «глобальный» в пределах своей организации (G-B07).

    `ADMIN` — глобальная роль владельца: видит журнал всех проектов.
    Не-администратору (роль допущена матрицей `READ_GLOBAL_JOURNALS`) журнал
    сужается до проектов его организации; `organization_id = NULL` → 403
    (fail-closed, а не «все компании»).
    """
    organization_id: UUID | None = None
    if project_id is None and not current_user.is_administrator():
        if current_user.organization_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Организация пользователя не задана",
            )
        organization_id = current_user.organization_id
    entries = await service.list_log(
        project_id=project_id,
        organization_id=organization_id,
        limit=limit,
    )
    return [
        AgentLogRead.model_validate(entry, from_attributes=True)
        for entry in entries
    ]
