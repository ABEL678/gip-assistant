"""Модели журнала решений/предложений и предложений эскалации RFI (G-B05/G-B06).

* `decision_journal` — единый append-only журнал человеческих решений:
  подтверждение/отклонение предложений, утверждение сущности из предложения,
  переходы ManagementDecision (кто, когда, роль, причина/основание).
* `rfi_escalation_proposals` — предложения эскалации просроченных RFI
  (детерминированное правило агента RFI, без мутации `rfi_state` до
  подтверждения уполномоченной ролью).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import RfiEscalationProposalStatus


class DecisionJournalModel(Base, TimestampMixin):
    """Запись журнала решений/предложений."""

    __tablename__ = "decision_journal"
    __table_args__ = (
        Index(
            "idx_decision_journal_project_created",
            "project_id",
            "created_at",
        ),
        Index(
            "idx_decision_journal_entity", "entity_type", "entity_id"
        ),
        Index("idx_decision_journal_proposal", "proposal_id"),
        Index("idx_decision_journal_action", "action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    from_status: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    to_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )


class RfiEscalationProposalModel(Base, TimestampMixin):
    """Предложение эскалации просроченных RFI."""

    __tablename__ = "rfi_escalation_proposals"
    __table_args__ = (
        Index(
            "idx_rfi_escalation_proposals_project_created",
            "project_id",
            "created_at",
        ),
        Index("idx_rfi_escalation_proposals_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[RfiEscalationProposalStatus] = mapped_column(
        Enum(
            RfiEscalationProposalStatus,
            name="rfi_escalation_proposal_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=RfiEscalationProposalStatus.PROPOSED,
    )
    items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
