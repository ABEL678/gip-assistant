"""Роуты спайна и управленческих решений (шаг 5.2).

Все эндпоинты — под `get_current_user`; действия «вниз» (sync/approve/send/
PATCH/flush) — только ГИП (403 иначе): на границе уходит утверждённое.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    ManagementDecisionServiceDep,
    ReleaseStageRepoDep,
    SpineCallLogRepoDep,
    SpineOutboxServiceDep,
    SpineSyncServiceDep,
)
from backend.src.application.dto.management_decision import (
    ManagementDecisionRead,
    ManagementDecisionStatusUpdate,
    ReleaseStageSyncRequest,
    SpineSyncResult,
)
from backend.src.application.dto.spine import SpineCallLogRead
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import SpineContract, UserRole
from backend.src.domain.value_objects.spine import GoalCandidate

router = APIRouter(prefix="/api", tags=["spine"])


class OutboxFlushRequest(BaseModel):
    """Ручной разбор очереди (действие ГИПа)."""

    limit: int = Field(default=10, ge=1, le=100)
    call_key: str | None = None


class OutboxFlushResult(BaseModel):
    processed: int = 0
    sent: int = 0
    failed: int = 0
    dead: int = 0
    errors: list[str] = Field(default_factory=list)
    revived: bool = False


def _require_gip(user: User) -> None:
    if user.role != UserRole.GIP:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="действие доступно только ГИПу",
        )


def _not_found(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=detail
    )


def _bad_request(err: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
    )


@router.post(
    "/release-stages/{stage_id}/sync",
    response_model=SpineSyncResult,
    summary="Утвердить и отправить состав/рамку этапа (К1/К2, действие ГИПа)",
)
async def sync_release_stage(
    stage_id: UUID,
    payload: ReleaseStageSyncRequest,
    user: CurrentUserDep,
    stage_repo: ReleaseStageRepoDep,
    sync_service: SpineSyncServiceDep,
) -> SpineSyncResult:
    _require_gip(user)
    stage = await stage_repo.get(stage_id)
    if stage is None:
        raise _not_found(f"ReleaseStage {stage_id} not found")

    candidate = (
        GoalCandidate(
            formulation=payload.goal_candidate.formulation,
            approved_by=payload.goal_candidate.approved_by,
            approved_at=payload.goal_candidate.approved_at,
        )
        if payload.goal_candidate
        else None
    )
    result = SpineSyncResult(status="ok")
    try:
        if SpineContract.K1 in payload.contracts:
            k1 = await sync_service.push_backlog_items(
                stage_id, mode="all", force=payload.force
            )
            result.k1_status = k1.status.value
            result.diagnostics.extend(k1.diagnostics)
            if k1.outbox_id:
                result.outbox_ids.append(k1.outbox_id)
            if k1.skipped:
                result.skipped = True
        if SpineContract.K2 in payload.contracts:
            k2 = await sync_service.push_release_stage_calendar(
                stage_id,
                goal_candidate=candidate,
                force=payload.force,
            )
            result.k2_status = k2.status.value
            result.diagnostics.extend(k2.diagnostics)
            if k2.outbox_id:
                result.outbox_ids.append(k2.outbox_id)
            if k2.skipped:
                result.skipped = True
    except ValueError as err:
        raise _bad_request(err) from err

    statuses = {result.k1_status, result.k2_status} - {None}
    if "failed" in statuses:
        result.status = "queued"
    elif statuses == {"skipped"}:
        result.status = "skipped"
    return result


@router.post(
    "/management-decisions/{decision_id}/approve",
    response_model=ManagementDecisionRead,
    summary="Утвердить решение (ГИП)",
)
async def approve_management_decision(
    decision_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ManagementDecisionRead:
    _require_gip(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        decision = await service.approve(decision_id, user)
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.post(
    "/management-decisions/{decision_id}/send",
    response_model=SpineSyncResult,
    summary="Передать след решения вниз по К1/К2 (ГИП)",
)
async def send_management_decision(
    decision_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> SpineSyncResult:
    _require_gip(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        k1, k2, decision = await service.send(decision_id, user)
    except ValueError as err:
        raise _bad_request(err) from err

    result = SpineSyncResult(
        status="ok",
        k1_status=k1.status.value,
        k2_status=k2.status.value,
        diagnostics=[*k1.diagnostics, *k2.diagnostics],
    )
    if k1.outbox_id:
        result.outbox_ids.append(k1.outbox_id)
    if k2.outbox_id:
        result.outbox_ids.append(k2.outbox_id)
    statuses = {k1.status.value, k2.status.value}
    if "failed" in statuses:
        result.status = "queued"
    if decision.status.value == "sent":
        result.status = "ok" if "failed" not in statuses else "queued"
    return result


@router.patch(
    "/management-decisions/{decision_id}",
    response_model=ManagementDecisionRead,
    summary="Ручной переход implemented/verified (только вперёд, ГИП)",
)
async def patch_management_decision(
    decision_id: UUID,
    payload: ManagementDecisionStatusUpdate,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ManagementDecisionRead:
    _require_gip(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        if payload.status == "implemented":
            decision = await service.mark_implemented(decision_id, user)
        else:
            decision = await service.mark_verified(decision_id, user)
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.get(
    "/spine/call-log",
    response_model=list[SpineCallLogRead],
    summary="Health: последние вызовы спайна",
)
async def get_spine_call_log(
    user: CurrentUserDep,
    log_repo: SpineCallLogRepoDep,
    limit: int = 50,
    contract: SpineContract | None = None,
    external_id: str | None = None,
) -> list[SpineCallLogRead]:
    entries = await log_repo.list_recent(
        min(max(limit, 1), 200),
        contract=contract,
        external_id=external_id,
    )
    return [SpineCallLogRead.model_validate(e) for e in entries]


@router.post(
    "/spine/outbox/flush",
    response_model=OutboxFlushResult,
    summary="Ручной разбор очереди недоставленного (ГИП)",
)
async def flush_spine_outbox(
    payload: OutboxFlushRequest,
    user: CurrentUserDep,
    outbox_service: SpineOutboxServiceDep,
) -> OutboxFlushResult:
    _require_gip(user)
    revived = False
    if payload.call_key:
        revived = await outbox_service.reset_dead(payload.call_key)
    processed = await outbox_service.process_due(payload.limit)
    return OutboxFlushResult(
        processed=processed.processed,
        sent=processed.sent,
        failed=processed.failed,
        dead=processed.dead,
        errors=processed.errors,
        revived=revived,
    )
