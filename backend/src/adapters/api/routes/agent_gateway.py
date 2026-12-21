"""Сервисная поверхность gateway→backend (G-B03/G-B04).

Каждый data-роут требует одновременно:
- валидный service-токен gateway→backend (`Authorization`, scope `gateway:proxy`);
- валидный agent-токен проектно-привязанного субъекта (`X-Agent-Token`):
  подпись/issuer/audience/срок/jti/отзыв/статус субъекта, профиль `agent_rfi`,
  scope, `project_id` = привязанному проекту, членство и полномочия владельца.

Проверки выполняет `GatewayAccessGuard.authorize` до вызова бизнес-сервиса.
`POST /tool-calls` — доверенный collector durable-журнала (только service-токен
со scope `audit:write`); сырых аргументов Tool он не принимает.

GET  /api/agent-gateway/rfis/overdue  — rfi:read       — просрочка (проекция)
GET  /api/agent-gateway/agent-log     — agentlog:read  — журнал AgentLog проекта
POST /api/agent-gateway/rfis          — rfi:write      — создать RFI в своём проекте
POST /api/agent-gateway/agent-log     — agentlog:write — уведомление в AgentLog проекта
POST /api/agent-gateway/tool-calls    — audit:write    — запись tool_call_logs

Агентский контур создания RFI всегда даёт `RfiState.OPEN`: `GatewayRfiCreate`
отвергает любое иное состояние (422), роут не берёт состояние из payload.
Escalated/closed/answered/registered/sent достигаются человеческим контуром
(PATCH) или подтверждением эскалации ГИП/ADMIN (`confirm`).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    AgentLogServiceDep,
    RfiAgentServiceDep,
    RfiServiceDep,
)
from backend.src.adapters.api.gateway_auth import (
    GatewayAccessGuardDep,
    ToolCallLogRepoDep,
    require_gateway_service_scope,
)
from backend.src.application.dto.agent import (
    AgentLogRead,
    GatewayNotificationCreate,
    GatewayRfiCreate,
    RfiOverdueRead,
    ToolCallLogCreate,
    ToolCallLogRead,
)
from backend.src.application.dto.rfi import RfiRead
from backend.src.domain.entities.tool_call_log import ToolCallLog
from backend.src.domain.services.agent_log_service import AgentLogService
from backend.src.domain.value_objects.enums import RfiState
from backend.src.domain.value_objects.permissions import Operation

router = APIRouter(prefix="/api/agent-gateway", tags=["agent-gateway"])


@router.get(
    "/rfis/overdue",
    response_model=list[RfiOverdueRead],
    summary="Просроченные RFI привязанного проекта (для агента)",
)
async def list_overdue_rfis(
    project_id: Annotated[UUID, Query(description="Проект-периметр агента")],
    guard: GatewayAccessGuardDep,
    service: RfiAgentServiceDep,
) -> list[RfiOverdueRead]:
    await guard.authorize(
        project_id=project_id,
        scope="rfi:read",
        operation=Operation.READ,
    )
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
    summary="Журнал AgentLog привязанного проекта (для агента)",
)
async def list_agent_log(
    guard: GatewayAccessGuardDep,
    service: RfiAgentServiceDep,
    project_id: Annotated[
        UUID | None, Query(description="Обязателен: проект-периметр агента")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AgentLogRead]:
    await guard.authorize(
        project_id=project_id,
        scope="agentlog:read",
        operation=Operation.READ,
    )
    entries = await service.list_log(project_id=project_id, limit=limit)
    return [
        AgentLogRead.model_validate(entry, from_attributes=True)
        for entry in entries
    ]


@router.post(
    "/rfis",
    response_model=RfiRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать RFI (единственная бизнес-мутация агента, только свой проект)",
)
async def create_rfi(
    payload: GatewayRfiCreate,
    guard: GatewayAccessGuardDep,
    service: RfiServiceDep,
) -> RfiRead:
    await guard.authorize(
        project_id=payload.project_id,
        scope="rfi:write",
        operation=Operation.CREATE,
    )
    try:
        task = await service.create(
            project_id=payload.project_id,
            title=payload.title,
            rfi_cause_decision_id=payload.rfi_cause_decision_id,
            rfi_cause_goal_id=payload.rfi_cause_goal_id,
            rfi_due_date=payload.rfi_due_date,
            # Вторая линия защиты: состояние для агента не берётся из payload
            # (DTO уже отвергает всё, кроме open/None).
            rfi_state=RfiState.OPEN,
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
    summary="Уведомление агента в AgentLog своего проекта (tool send_notification)",
)
async def write_agent_log(
    payload: GatewayNotificationCreate,
    guard: GatewayAccessGuardDep,
    service: AgentLogServiceDep,
) -> AgentLogRead:
    await guard.authorize(
        project_id=payload.project_id,
        scope="agentlog:write",
        operation=Operation.CREATE,
    )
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


@router.post(
    "/tool-calls",
    response_model=ToolCallLogRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_gateway_service_scope("audit:write"))],
    summary="Доверенный приём durable-журнала вызовов Tool (без ПД/секретов)",
)
async def collect_tool_call(
    payload: ToolCallLogCreate,
    repo: ToolCallLogRepoDep,
) -> ToolCallLogRead:
    summary = None
    if payload.argument_summary is not None:
        summary = {
            key: item.model_dump(exclude_none=True)
            for key, item in payload.argument_summary.items()
        }
    entry = ToolCallLog(
        request_id=payload.request_id,
        correlation_id=payload.correlation_id,
        subject_id=payload.subject_id,
        subject_name=payload.subject_name,
        token_jti=payload.token_jti,
        project_id=payload.project_id,
        profile=payload.profile,
        tool=payload.tool,
        scopes=list(payload.scopes),
        required_scope=payload.required_scope,
        decision=payload.decision,
        status=payload.status,
        duration_ms=payload.duration_ms,
        argument_bytes=payload.argument_bytes,
        argument_hash=payload.argument_hash,
        argument_summary=summary,
        error_code=payload.error_code,
        reason=payload.reason,
    )
    saved = await repo.add(entry)
    return ToolCallLogRead.model_validate(saved, from_attributes=True)
