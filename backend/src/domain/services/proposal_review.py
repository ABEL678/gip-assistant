"""Общие помощники ревью предложений (G-B05/G-B06).

Аннотация отклонённых предложений (статус + след «кто/когда/причина») и
построение записи журнала отклонения. Домен чистый: без FastAPI/SQLAlchemy.
"""

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    ACTION_REJECT_PROPOSAL,
    DecisionJournalEntry,
)

#: Максимальная длина причины отклонения (символы).
MAX_REASON_LENGTH = 2000


def normalize_reason(reason: str | None) -> str | None:
    """Очистить причину: пустая строка → None, длина ограничена."""
    if reason is None:
        return None
    text = reason.strip()
    if not text:
        return None
    return text[:MAX_REASON_LENGTH]


def latest_rejections_by_proposal(
    entries: Iterable[DecisionJournalEntry],
) -> dict[UUID, DecisionJournalEntry]:
    """Последнее отклонение на proposal_id (entries в порядке created_at ASC)."""
    latest: dict[UUID, DecisionJournalEntry] = {}
    for entry in entries:
        if entry.proposal_id is not None:
            latest[entry.proposal_id] = entry
    return latest


def annotate_rejections(
    proposals: Iterable[Any],
    rejections: dict[UUID, DecisionJournalEntry],
) -> list[Any]:
    """Пометить отклонённые предложения статусом rejected и следом.

    Предметы предложений — доменные объекты/DTO с полями `id`, `status`,
    `rejected_by`, `rejected_at`, `rejection_reason`. Возвращает тот же
    список (мутирует элементы на месте).
    """
    items = list(proposals)
    for proposal in items:
        entry = rejections.get(getattr(proposal, "id", None))
        if entry is None:
            continue
        proposal.status = "rejected"
        proposal.rejected_by = entry.actor_user_id
        proposal.rejected_at = entry.created_at
        proposal.rejection_reason = entry.reason
    return items


def build_rejection_entry(
    *,
    project_id: UUID,
    entity_type: str,
    proposal_id: UUID,
    actor_user_id: UUID | None,
    actor_role: str | None,
    reason: str | None,
    details: dict[str, Any] | None = None,
) -> DecisionJournalEntry:
    """Запись журнала «предложение отклонено»."""
    return DecisionJournalEntry(
        project_id=project_id,
        action=ACTION_REJECT_PROPOSAL,
        entity_type=entity_type,
        entity_id=proposal_id,
        proposal_id=proposal_id,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        reason=normalize_reason(reason),
        details=details,
    )
