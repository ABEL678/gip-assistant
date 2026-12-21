"""Роуты для RFI (Task с is_rfi=true).

GET    /api/projects/{id}/rfis/proposals              — предложения RFI
POST   /api/projects/{id}/rfis/from-proposal          — утвердить предложение (создать RFI)
GET    /api/projects/{id}/rfis                         — список RFI
POST   /api/projects/{id}/rfis                         — создать RFI
GET    /api/rfis/{id}                                  — RFI по ID
PATCH  /api/rfis/{id}                                  — обновить RFI
DELETE /api/rfis/{id}                                  — удалить RFI
POST   /api/rfis/{id}/escalate                         — эскалировать RFI
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    ROLE_GUARD,
    require_gip_or_admin,
)
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    GoalRepoDep,
    RfiProposalServiceDep,
    RfiServiceDep,
)
from backend.src.application.dto.decision_journal import (
    DecisionJournalRead,
    ProposalRejectIn,
)
from backend.src.application.dto.rfi import (
    RfiCreate,
    RfiEscalateIn,
    RfiProposal,
    RfiProposalApprove,
    RfiRead,
    RfiUpdate,
)
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.rfi_proposal_service import (
    goal_rfi_blocked_reason,
)
from backend.src.domain.value_objects.enums import RfiState

router = APIRouter(
    prefix="/api",
    tags=["rfis"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


# ---------- Proposals (ДО /{rfi_id}!) ----------


@router.get(
    "/projects/{project_id}/rfis/proposals",
    response_model=list[RfiProposal],
    summary="Предложенные RFI (из правил)",
)
async def list_rfis_proposals(
    project_id: UUID,
    service: RfiProposalServiceDep,
) -> list[RfiProposal]:
    return await service.propose_rfis(project_id)


@router.post(
    "/projects/{project_id}/rfis/from-proposal",
    response_model=RfiRead,
    status_code=status.HTTP_201_CREATED,
    summary="Утвердить предложенный RFI (создать)",
)
async def create_rfi_from_proposal(
    project_id: UUID,
    payload: RfiProposalApprove,
    service: RfiServiceDep,
    goal_repo: GoalRepoDep,
    proposal_service: RfiProposalServiceDep,
    current_user: CurrentUserDep,
) -> RfiRead:
    # formulation → title, rationale → description; причина — ровно одна
    # (XOR проверен в DTO `RfiProposalApprove`, домен проверит ещё раз).
    #
    # Перепроверка основания по причине-цели: предложение эфемерно и живёт
    # в клиенте до refetch, а вердикт валидатора и состояние цели могли
    # измениться между показом и кликом. Создавать RFI по цели, у которой
    # вердикт уже не `no_data` или которая закрыта, нельзя — 409 и ничего
    # не создаётся.
    # След «утверждено из предложения» (G-B06): proposal_id необязателен;
    # отклонённое предложение утвердить нельзя (409).
    proposal_id = payload.proposal_id
    if payload.rfi_cause_goal_id is not None:
        goal = await goal_repo.get_by_id(payload.rfi_cause_goal_id)
        if goal is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Цель {payload.rfi_cause_goal_id} не найдена:"
                    " предложение устарело — обновите список предложений"
                ),
            )
        blocked_reason = goal_rfi_blocked_reason(goal)
        if blocked_reason is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=blocked_reason,
            )
    try:
        await proposal_service.ensure_proposal_approvable(
            project_id, proposal_id
        )
        approved_at = datetime.now(UTC) if proposal_id is not None else None
        task = await service.create(
            project_id=project_id,
            title=payload.formulation,
            rfi_cause_decision_id=payload.rfi_cause_decision_id,
            rfi_cause_goal_id=payload.rfi_cause_goal_id,
            rfi_due_date=payload.rfi_due_date,
            rfi_state=payload.rfi_state,
            description=payload.rationale,
            source_proposal_id=proposal_id,
            proposal_approved_by=(
                current_user.id if proposal_id is not None else None
            ),
            proposal_approved_at=approved_at,
        )
        await proposal_service.record_proposal_approval(
            project_id=project_id,
            rfi_id=task.id,
            proposal_id=proposal_id,
            actor=current_user,
            details={
                "formulation": payload.formulation,
                "rfi_cause_decision_id": (
                    str(payload.rfi_cause_decision_id)
                    if payload.rfi_cause_decision_id is not None
                    else None
                ),
                "rfi_cause_goal_id": (
                    str(payload.rfi_cause_goal_id)
                    if payload.rfi_cause_goal_id is not None
                    else None
                ),
            },
        )
    except ProposalNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    except ProposalConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(err)
        ) from err
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        # Защита от дубля параллельным подтверждением: частичный уникальный
        # индекс `uq_tasks_rfi_open_cause_goal` / `..._decision` (открытый RFI
        # по одной причине — один) либо иное нарушение целостности.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "По этой причине уже есть открытый RFI —"
                " обновите список предложений"
            ),
        ) from err
    return RfiRead.model_validate(task, from_attributes=True)


@router.post(
    "/projects/{project_id}/rfis/proposals/reject",
    response_model=DecisionJournalRead,
    summary="Отклонить эфемерное предложение RFI (сохраняется на сервере)",
)
async def reject_rfi_proposal(
    project_id: UUID,
    payload: ProposalRejectIn,
    service: RfiProposalServiceDep,
    current_user: CurrentUserDep,
) -> DecisionJournalRead:
    try:
        entry = await service.reject_proposal(
            project_id,
            payload.proposal_id,
            actor_user_id=current_user.id,
            actor_role=current_user.role.value,
            reason=payload.reason,
        )
    except ProposalNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    except ProposalConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(err)
        ) from err
    return DecisionJournalRead.model_validate(entry, from_attributes=True)


# ---------- RFI CRUD ----------


@router.get(
    "/projects/{project_id}/rfis",
    response_model=list[RfiRead],
    summary="Список RFI проекта",
)
async def list_rfis(
    project_id: UUID,
    service: RfiServiceDep,
) -> list[RfiRead]:
    rfis = await service.list_by_project(project_id)
    return [RfiRead.model_validate(r, from_attributes=True) for r in rfis]


@router.post(
    "/projects/{project_id}/rfis",
    response_model=RfiRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать RFI",
)
async def create_rfi(
    project_id: UUID,
    payload: RfiCreate,
    service: RfiServiceDep,
) -> RfiRead:
    try:
        task = await service.create(
            project_id=project_id,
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


@router.get(
    "/rfis/{rfi_id}",
    response_model=RfiRead,
    summary="RFI по ID",
)
async def get_rfi(
    rfi_id: UUID,
    service: RfiServiceDep,
) -> RfiRead:
    task = await service.get(rfi_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"RFI {rfi_id} not found",
        )
    return RfiRead.model_validate(task, from_attributes=True)


@router.patch(
    "/rfis/{rfi_id}",
    response_model=RfiRead,
    summary="Обновить RFI",
)
async def update_rfi(
    rfi_id: UUID,
    payload: RfiUpdate,
    service: RfiServiceDep,
) -> RfiRead:
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    try:
        task = await service.update(rfi_id, **data)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"RFI {rfi_id} not found",
        )
    return RfiRead.model_validate(task, from_attributes=True)


@router.delete(
    "/rfis/{rfi_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить RFI",
)
async def delete_rfi(
    rfi_id: UUID,
    service: RfiServiceDep,
) -> None:
    try:
        await service.delete(rfi_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err


@router.post(
    "/rfis/{rfi_id}/escalate",
    response_model=RfiRead,
    summary="Эскалировать RFI вручную (ГИП/ADMIN, запись в журнал)",
)
async def escalate_rfi(
    rfi_id: UUID,
    service: RfiServiceDep,
    current_user: CurrentUserDep,
    payload: RfiEscalateIn | None = None,
) -> RfiRead:
    # Ручное действие человека (не агент): только ГИП/ADMIN, как решение по
    # RFI; более широкий круг ролей матрицы (GROUP_LEAD/ORG_HEAD) — 403.
    require_gip_or_admin(current_user)
    try:
        task = await service.escalate_manual(
            rfi_id,
            actor=current_user,
            reason=payload.reason if payload is not None else None,
        )
    except PermissionError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(err)
        ) from err
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return RfiRead.model_validate(task, from_attributes=True)
