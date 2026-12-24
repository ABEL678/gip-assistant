"""DTO единого журнала решений/предложений (G-B05/G-B06)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.entities.decision_journal import DecisionJournalEntry

#: Предел длины причины/основания в запросах ревью.
MAX_REASON_LENGTH = 2000


class DecisionJournalRead(BaseModel):
    """Запись журнала решений/предложений."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    action: str
    entity_type: str
    entity_id: UUID | None = None
    proposal_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_role: str | None = None
    reason: str | None = None
    from_status: str | None = None
    to_status: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class ProposalRejectIn(BaseModel):
    """Тело запроса отклонения эфемерного предложения (цель/решение/RFI)."""

    proposal_id: UUID
    reason: str | None = Field(default=None, max_length=MAX_REASON_LENGTH)


class ProposalDecisionIn(BaseModel):
    """Тело confirm/reject предложения эскалации RFI (G-B05)."""

    proposal_id: UUID
    reason: str | None = Field(default=None, max_length=MAX_REASON_LENGTH)


class ManagementDecisionTransitionIn(BaseModel):
    """Необязательное тело перехода ManagementDecision: основание/причина."""

    reason: str | None = Field(default=None, max_length=MAX_REASON_LENGTH)


class ManagementDecisionTransitionRead(BaseModel):
    """Запись истории переходов ManagementDecision (G-F04, G-B08).

    `details`/`proposal_id` добавлены аддитивно (G-B08): результат перехода
    (например, `result=k1_ok`, план/версия) и след предложения-источника.
    """

    id: UUID
    decision_id: UUID
    from_status: str | None = None
    to_status: str | None = None
    actor_user_id: UUID | None = None
    actor_role: str | None = None
    reason: str | None = None
    proposal_id: UUID | None = None
    details: dict[str, Any] | None = None
    created_at: datetime

    @classmethod
    def from_entry(
        cls, entry: DecisionJournalEntry
    ) -> "ManagementDecisionTransitionRead":
        return cls(
            id=entry.id,
            decision_id=entry.entity_id or entry.project_id,
            from_status=entry.from_status,
            to_status=entry.to_status,
            actor_user_id=entry.actor_user_id,
            actor_role=entry.actor_role,
            reason=entry.reason,
            proposal_id=entry.proposal_id,
            details=entry.details,
            created_at=entry.created_at,
        )
