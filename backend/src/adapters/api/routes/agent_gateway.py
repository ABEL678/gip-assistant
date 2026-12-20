"""Сервисная поверхность gateway→backend (шаг 4.3).

Отдельный, явно защищённый набор эндпоинтов `/api/agent-gateway/*` для
MCP-шлюза `gip-mcp-gateway`. Пользовательские JWT здесь не действуют:
аутентификация — сервисный токен (`GATEWAY_TOKEN_SECRET`, JWT HS256),
проверка scope (`require_gateway_scope`) и периметра проекта
(`ensure_gateway_project`): проект из запроса обязан входить в клейм
`projects` токена, иначе 403 **до** обращения к сервису/БД. Токен без
клейма `projects` (старый выпуск) прав на проектные операции не имеет.

Роуты только проксируют в существующие сервисы (`RfiService`,
`RfiAgentService`, `AgentLogService`): SQL и бизнес-логики здесь нет.

GET  /api/agent-gateway/rfis/overdue  — scope rfi:read       — просрочка (проект обязателен)
GET  /api/agent-gateway/agent-log     — scope agentlog:read  — журнал AgentLog (проект обязателен)
POST /api/agent-gateway/rfis          — scope rfi:write      — создать RFI (проект в теле)
POST /api/agent-gateway/agent-log     — scope agentlog:write — уведомление в AgentLog (проект в теле)
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    AgentLogServiceDep,
    GatewayPrincipalDep,
    RfiAgentServiceDep,
    RfiServiceDep,
    ensure_gateway_project,
    require_gateway_scope,
)
from backend.src.application.dto.agent import (
    AgentLogRead,
    GatewayNotificationCreate,
    GatewayRfiCreate,
    RfiOverdueRead,
)
from backend.src.application.dto.rfi import RfiRead
from backend.src.domain.services.agent_log_service import AgentLogService
from backend.src.domain.value_objects.enums import RfiState

router = APIRouter(prefix="/api/agent-gateway", tags=["agent-gateway"])


@router.get(
    "/rfis/overdue",
    response_model=list[RfiOverdueRead],
    dependencies=[Depends(require_gateway_scope("rfi:read"))],
    summary="Просроченные RFI проекта (для агента)",
)
async def list_overdue_rfis(
    project_id: Annotated[UUID, Query(description="Проект-периметр агента")],
    principal: GatewayPrincipalDep,
    service: RfiAgentServiceDep,
) -> list[RfiOverdueRead]:
    ensure_gateway_project(principal, project_id)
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
    "/agent-log",
    response_model=list[AgentLogRead],
    dependencies=[Depends(require_gateway_scope("agentlog:read"))],
    summary="Журнал AgentLog (для агента)",
)
async def list_agent_log(
    principal: GatewayPrincipalDep,
    service: RfiAgentServiceDep,
    project_id: Annotated[
        UUID, Query(description="Проект-периметр агента (обязателен)")
    ],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AgentLogRead]:
    ensure_gateway_project(principal, project_id)
    entries = await service.list_log(project_id=project_id, limit=limit)
    return [
        AgentLogRead.model_validate(entry, from_attributes=True)
        for entry in entries
    ]


@router.post(
    "/rfis",
    response_model=RfiRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_gateway_scope("rfi:write"))],
    summary="Создать RFI (единственная бизнес-мутация агента)",
)
async def create_rfi(
    payload: GatewayRfiCreate,
    principal: GatewayPrincipalDep,
    service: RfiServiceDep,
) -> RfiRead:
    ensure_gateway_project(principal, payload.project_id)
    try:
        task = await service.create(
            project_id=payload.project_id,
            title=payload.title,
            rfi_cause_decision_id=payload.rfi_cause_decision_id,
            rfi_cause_goal_id=payload.rfi_cause_goal_id,
            rfi_due_date=payload.rfi_due_date,
            rfi_state=payload.rfi_state or RfiState.OPEN,
            deadline=payload.deadline,
            assignee_id=payload.assignee_id,
            is_complex=payload.is_complex,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    return RfiRead.model_validate(task, from_attributes=True)


@router.post(
    "/agent-log",
    response_model=AgentLogRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_gateway_scope("agentlog:write"))],
    summary="Уведомление агента в AgentLog (tool send_notification)",
)
async def write_agent_log(
    payload: GatewayNotificationCreate,
    principal: GatewayPrincipalDep,
    service: AgentLogServiceDep,
) -> AgentLogRead:
    ensure_gateway_project(principal, payload.project_id)
    evidence = {"message": payload.message} if payload.message else None
    try:
        entry = await service.record(
            action=AgentLogService.ACTION_NOTIFY,
            project_id=payload.project_id,
            entity_type=payload.entity_type,
            entity_id=payload.entity_id,
            evidence=evidence,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return AgentLogRead.model_validate(entry, from_attributes=True)
