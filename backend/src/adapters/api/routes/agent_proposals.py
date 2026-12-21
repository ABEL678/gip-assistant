"""Проектные роуты агента RFI (G-B05): предложение и решение человека.

POST /api/projects/{project_id}/agents/rfi/run
     — запуск детерминированного анализа: создаёт предложение эскалации
       (rfi_state НЕ меняется), возвращает предпросмотр с основанием.
GET  /api/projects/{project_id}/agents/rfi/proposals
     — предложения эскалации проекта (фильтр status, limit).
POST /api/projects/{project_id}/agents/rfi/proposals/confirm
     — подтвердить (только ГИП/ADMIN): применить эскалацию к перечисленным
       RFI; идемпотентно; устаревшее предложение → 409.
POST /api/projects/{project_id}/agents/rfi/proposals/reject
     — отклонить (только ГИП/ADMIN): RFI не меняются, отказ в журнале.

Все маршруты — под AUTH_GUARDED (JWT + членство в проекте: чужой → 404) и
ROLE_GUARD (матрица роль × метод).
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
    RfiAgentRunRead,
    RfiEscalationItemRead,
    RfiEscalationProposalRead,
)
from backend.src.application.dto.decision_journal import ProposalDecisionIn
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.rfi_agent_service import RfiAgentService
from backend.src.domain.value_objects.enums import RfiEscalationProposalStatus

router = APIRouter(
    prefix="/api/projects/{project_id}/agents/rfi",
    tags=["agents"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.post(
    "/run",
    response_model=RfiAgentRunRead,
    summary="Анализ просрочки агента RFI: предложение эскалации (без мутаций)",
)
async def run_rfi_agent_proposal(
    project_id: UUID,
    service: RfiAgentServiceDep,
    current_user: CurrentUserDep,
) -> RfiAgentRunRead:
    try:
        result = await service.run(
            project_id=project_id,
            actor_user_id=current_user.id,
        )
    except PermissionError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(err)
        ) from err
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
        escalated=[],
        failed=[],
        log_id=result.log_id,
    )


@router.get(
    "/proposals",
    response_model=list[RfiEscalationProposalRead],
    summary="Предложения эскалации RFI проекта",
)
async def list_rfi_escalation_proposals(
    project_id: UUID,
    service: RfiAgentServiceDep,
    status_filter: Annotated[
        RfiEscalationProposalStatus | None,
        Query(alias="status", description="Фильтр по статусу"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RfiEscalationProposalRead]:
    proposals = await service.list_proposals(
        project_id, status=status_filter, limit=limit
    )
    return [
        RfiEscalationProposalRead.model_validate(p, from_attributes=True)
        for p in proposals
    ]


@router.post(
    "/proposals/confirm",
    response_model=RfiEscalationProposalRead,
    summary="Подтвердить эскалацию RFI (ГИП/ADMIN)",
)
async def confirm_rfi_escalation_proposal(
    project_id: UUID,
    payload: ProposalDecisionIn,
    service: RfiAgentServiceDep,
    current_user: CurrentUserDep,
) -> RfiEscalationProposalRead:
    try:
        proposal = await service.confirm(
            project_id,
            payload.proposal_id,
            user=current_user,
            reason=payload.reason,
        )
    except PermissionError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(err)
        ) from err
    except ProposalNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    except ProposalConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return RfiEscalationProposalRead.model_validate(
        proposal, from_attributes=True
    )


@router.post(
    "/proposals/reject",
    response_model=RfiEscalationProposalRead,
    summary="Отклонить эскалацию RFI (ГИП/ADMIN, без изменений RFI)",
)
async def reject_rfi_escalation_proposal(
    project_id: UUID,
    payload: ProposalDecisionIn,
    service: RfiAgentServiceDep,
    current_user: CurrentUserDep,
) -> RfiEscalationProposalRead:
    try:
        proposal = await service.reject(
            project_id,
            payload.proposal_id,
            user=current_user,
            reason=payload.reason,
        )
    except PermissionError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(err)
        ) from err
    except ProposalNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    except ProposalConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(err)
        ) from err
    except IntegrityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="conflict"
        ) from err
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return RfiEscalationProposalRead.model_validate(
        proposal, from_attributes=True
    )
