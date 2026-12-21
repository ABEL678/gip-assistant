"""Роуты для целей (Goal).

POST   /api/projects/{id}/goals                     — создать цель
GET    /api/projects/{id}/goals                     — список целей проекта
GET    /api/projects/{id}/goals/proposals           — предложенные цели
GET    /api/projects/{id}/goals/standard-proposals  — предложенные стандарты
POST   /api/projects/{id}/goals/from-proposal       — утвердить предложение
GET    /api/goals/{id}                              — цель по ID
PATCH  /api/goals/{id}                              — обновить цель
DELETE /api/goals/{id}                              — удалить цель
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    GoalProposalServiceDep,
    GoalServiceDep,
    GoalValidatorsDep,
    GoalValidatorServiceDep,
    ProposalProtocolServiceDep,
    SimilarityMatrixServiceDep,
)
from backend.src.application.dto.decision_journal import (
    DecisionJournalRead,
    ProposalRejectIn,
)
from backend.src.application.dto.goal import (
    GoalCreate,
    GoalProposalApprove,
    GoalProposalRead,
    GoalRead,
    GoalUpdate,
)
from backend.src.application.dto.protocol_summary import ProtocolSummary
from backend.src.application.dto.similarity_link import SimilarityMatrixResponse
from backend.src.application.dto.validation_result import ValidationResult
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)

router = APIRouter(
    prefix="/api",
    tags=["goals"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


# ---------- Goals (CRUD) ----------


@router.post(
    "/projects/{project_id}/goals",
    response_model=GoalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать цель в проекте",
)
async def create_goal(
    project_id: UUID,
    payload: GoalCreate,
    service: GoalServiceDep,
) -> GoalRead:
    try:
        created = await service.create(
            project_id=project_id,
            formulation=payload.formulation,
            premise_ids=payload.premise_ids,
            deadline=payload.deadline,
            responsible_id=payload.responsible_id,
            priority=payload.priority,
            state=payload.state,
            created_by=payload.created_by,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    return GoalRead.model_validate(created, from_attributes=True)


@router.get(
    "/projects/{project_id}/goals",
    response_model=list[GoalRead],
    summary="Список целей проекта",
)
async def list_goals(
    project_id: UUID,
    service: GoalServiceDep,
) -> list[GoalRead]:
    goals = await service.list_by_project(project_id)
    return [GoalRead.model_validate(g, from_attributes=True) for g in goals]


# ---------- Proposals (ДО /{goal_id}!) ----------


@router.get(
    "/projects/{project_id}/goals/proposals",
    response_model=list[GoalProposalRead],
    summary="Предложенные цели (из вводных)",
)
async def get_goal_proposals(
    project_id: UUID,
    service: GoalProposalServiceDep,
) -> list[GoalProposalRead]:
    proposals = await service.propose_goals(project_id)
    return [GoalProposalRead.model_validate(p, from_attributes=True) for p in proposals]


@router.get(
    "/projects/{project_id}/goals/standard-proposals",
    response_model=list[dict[str, Any]],
    summary="Предложенные стандарты (из ТЗ)",
)
async def get_standard_proposals(
    project_id: UUID,
    service: GoalProposalServiceDep,
) -> list[dict[str, Any]]:
    standards = await service.propose_standards(project_id)
    return standards


@router.post(
    "/projects/{project_id}/goals/from-proposal",
    response_model=GoalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Утвердить предложенную цель",
)
async def approve_goal_proposal(
    project_id: UUID,
    payload: GoalProposalApprove,
    service: GoalServiceDep,
    current_user: CurrentUserDep,
) -> GoalRead:
    # След «утверждено из предложения» (G-B06): proposal_id необязателен —
    # старые клиенты без него работают как раньше (без следа в журнале).
    proposal_id = payload.proposal_id
    approved_at = datetime.now(UTC) if proposal_id is not None else None
    try:
        await service.ensure_proposal_approvable(project_id, proposal_id)
        created = await service.create(
            project_id=project_id,
            formulation=payload.formulation,
            premise_ids=payload.premise_ids,
            deadline=payload.deadline,
            priority=payload.priority,
            source_proposal_id=proposal_id,
            proposal_approved_by=(
                current_user.id if proposal_id is not None else None
            ),
            proposal_approved_at=approved_at,
        )
        await service.record_proposal_approval(
            project_id=project_id,
            goal_id=created.id,
            proposal_id=proposal_id,
            actor=current_user,
            details={"formulation": payload.formulation},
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
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    return GoalRead.model_validate(created, from_attributes=True)


@router.post(
    "/projects/{project_id}/goals/proposals/reject",
    response_model=DecisionJournalRead,
    summary="Отклонить предложение цели (сохраняется на сервере)",
)
async def reject_goal_proposal(
    project_id: UUID,
    payload: ProposalRejectIn,
    service: GoalProposalServiceDep,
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
    return DecisionJournalRead.model_validate(entry, from_attributes=True)


# ---------- Goals (CRUD continued) ----------


@router.get(
    "/goals/{goal_id}",
    response_model=GoalRead,
    summary="Цель по ID",
)
async def get_goal(
    goal_id: UUID,
    service: GoalServiceDep,
) -> GoalRead:
    goal = await service.get(goal_id)
    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goal {goal_id} not found",
        )
    return GoalRead.model_validate(goal, from_attributes=True)


@router.patch(
    "/goals/{goal_id}",
    response_model=GoalRead,
    summary="Обновить цель",
)
async def update_goal(
    goal_id: UUID,
    payload: GoalUpdate,
    service: GoalServiceDep,
) -> GoalRead:
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    try:
        updated = await service.update(goal_id, **data)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goal {goal_id} not found",
        )
    return GoalRead.model_validate(updated, from_attributes=True)


@router.delete(
    "/goals/{goal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить цель",
)
async def delete_goal(
    goal_id: UUID,
    service: GoalServiceDep,
) -> None:
    try:
        await service.delete(goal_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err


# ---------- Validation & similarity ----------


@router.post(
    "/goals/{goal_id}/validate",
    response_model=ValidationResult,
    summary="Валидация цели по правилам",
)
async def validate_goal(
    goal_id: UUID,
    service: GoalValidatorServiceDep,
) -> ValidationResult:
    try:
        return await service.validate(goal_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err


@router.get(
    "/projects/{project_id}/goals/similarity-matrix",
    response_model=SimilarityMatrixResponse,
    summary="Матрица смежников разделов",
)
async def get_similarity_matrix(
    project_id: UUID,
    service: SimilarityMatrixServiceDep,
) -> SimilarityMatrixResponse:
    links = await service.find_links(project_id)
    return SimilarityMatrixResponse(links=links)


@router.post(
    "/projects/{project_id}/goals/proposals/run-3-times",
    response_model=ProtocolSummary,
    summary="Протокол 3 прогонов валидации",
)
async def run_3_times(
    project_id: UUID,
    service: ProposalProtocolServiceDep,
    validators: GoalValidatorsDep,
) -> ProtocolSummary:
    return await service.run(project_id=project_id, validators=validators)
