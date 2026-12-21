"""Роут единого журнала решений/предложений (G-B06).

GET /api/projects/{project_id}/decision-journal
    — записи журнала проекта (кто, когда, роль, причина/основание):
      подтверждение/отклонение предложений эскалации RFI, отклонение
      предложений целей/решений/RFI, утверждение сущностей из предложения,
      переходы ManagementDecision (`action=status_transition`).

Под AUTH_GUARDED (JWT + членство в проекте) и ROLE_GUARD (READ — все роли).
"""

from uuid import UUID

from fastapi import APIRouter, Query

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import DecisionJournalRepoDep
from backend.src.application.dto.decision_journal import DecisionJournalRead

router = APIRouter(
    prefix="/api",
    tags=["decision-journal"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.get(
    "/projects/{project_id}/decision-journal",
    response_model=list[DecisionJournalRead],
    summary="Журнал решений/предложений проекта (новые первыми)",
)
async def list_decision_journal(
    project_id: UUID,
    journal_repo: DecisionJournalRepoDep,
    entity_type: str | None = Query(default=None),
    entity_id: UUID | None = Query(default=None),
    action: str | None = Query(default=None),
    proposal_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[DecisionJournalRead]:
    entries = await journal_repo.list_recent(
        project_id=project_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        proposal_id=proposal_id,
        limit=limit,
    )
    return [
        DecisionJournalRead.model_validate(entry, from_attributes=True)
        for entry in entries
    ]
