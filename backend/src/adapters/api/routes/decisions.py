"""Роуты для решений (Decision).

POST   /api/projects/{id}/decisions               — создать решение
GET    /api/projects/{id}/decisions               — список решений проекта
GET    /api/projects/{id}/decisions/proposals     — предложенные решения
POST   /api/projects/{id}/decisions/from-proposal — утвердить предложение
GET    /api/decisions/{id}                        — решение по ID
PATCH  /api/decisions/{id}                        — обновить решение
DELETE /api/decisions/{id}                        — удалить решение
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    DecisionProposalServiceDep,
    DecisionServiceDep,
)
from backend.src.application.dto.decision import (
    DecisionCreate,
    DecisionProposal,
    DecisionProposalApprove,
    DecisionRead,
    DecisionUpdate,
)
from backend.src.application.dto.decision_journal import (
    DecisionJournalRead,
    ProposalRejectIn,
)
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)

router = APIRouter(
    prefix="/api",
    tags=["decisions"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.post(
    "/projects/{project_id}/decisions",
    response_model=DecisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать решение в проекте",
)
async def create_decision(
    project_id: UUID,
    payload: DecisionCreate,
    service: DecisionServiceDep,
) -> DecisionRead:
    try:
        created = await service.create(
            project_id=project_id,
            formulation=payload.formulation,
            premise_ids=payload.premise_ids,
            goal_ids=payload.goal_ids,
            rationale=payload.rationale,
            context=payload.context,
            deadline=payload.deadline,
            state=payload.state,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    return DecisionRead.model_validate(created, from_attributes=True)


@router.get(
    "/projects/{project_id}/decisions",
    response_model=list[DecisionRead],
    summary="Список решений проекта",
)
async def list_decisions(
    project_id: UUID,
    service: DecisionServiceDep,
) -> list[DecisionRead]:
    decisions = await service.list_by_project(project_id)
    return [DecisionRead.model_validate(d, from_attributes=True) for d in decisions]


# ---------- Proposals (ДО /{decision_id}!) ----------


@router.get(
    "/projects/{project_id}/decisions/proposals",
    response_model=list[DecisionProposal],
    summary="Предложенные решения (из целей)",
)
async def get_decision_proposals(
    project_id: UUID,
    service: DecisionProposalServiceDep,
) -> list[DecisionProposal]:
    proposals = await service.propose_decisions(project_id)
    return [DecisionProposal.model_validate(p, from_attributes=True) for p in proposals]


@router.post(
    "/projects/{project_id}/decisions/from-proposal",
    response_model=DecisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Утвердить предложенное решение",
)
async def approve_decision_proposal(
    project_id: UUID,
    payload: DecisionProposalApprove,
    service: DecisionServiceDep,
    current_user: CurrentUserDep,
) -> DecisionRead:
    # След «утверждено из предложения» (G-B06); proposal_id необязателен.
    proposal_id = payload.proposal_id
    approved_at = datetime.now(UTC) if proposal_id is not None else None
    try:
        await service.ensure_proposal_approvable(project_id, proposal_id)
        created = await service.create(
            project_id=project_id,
            formulation=payload.formulation,
            premise_ids=payload.premise_ids,
            goal_ids=payload.goal_ids,
            rationale=payload.rationale,
            source_proposal_id=proposal_id,
            proposal_approved_by=(
                current_user.id if proposal_id is not None else None
            ),
            proposal_approved_at=approved_at,
        )
        await service.record_proposal_approval(
            project_id=project_id,
            decision_id=created.id,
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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    return DecisionRead.model_validate(created, from_attributes=True)


@router.post(
    "/projects/{project_id}/decisions/proposals/reject",
    response_model=DecisionJournalRead,
    summary="Отклонить предложение решения (сохраняется на сервере)",
)
async def reject_decision_proposal(
    project_id: UUID,
    payload: ProposalRejectIn,
    service: DecisionProposalServiceDep,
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


# ---------- Decisions (CRUD continued) ----------


@router.get(
    "/decisions/{decision_id}",
    response_model=DecisionRead,
    summary="Решение по ID",
)
async def get_decision(
    decision_id: UUID,
    service: DecisionServiceDep,
) -> DecisionRead:
    decision = await service.get(decision_id)
    if decision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Decision {decision_id} not found",
        )
    return DecisionRead.model_validate(decision, from_attributes=True)


@router.patch(
    "/decisions/{decision_id}",
    response_model=DecisionRead,
    summary="Обновить решение",
)
async def update_decision(
    decision_id: UUID,
    payload: DecisionUpdate,
    service: DecisionServiceDep,
) -> DecisionRead:
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    try:
        updated = await service.update(decision_id, **data)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Decision {decision_id} not found",
        )
    return DecisionRead.model_validate(updated, from_attributes=True)


@router.delete(
    "/decisions/{decision_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить решение",
)
async def delete_decision(
    decision_id: UUID,
    service: DecisionServiceDep,
) -> None:
    try:
        await service.delete(decision_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
