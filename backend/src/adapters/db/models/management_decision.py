"""Модель ManagementDecision (таблица management_decisions, шаг 5.2)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    ManagementDecisionStatus,
)


class ManagementDecisionModel(Base, TimestampMixin):
    """Управленческое решение со следом (пакет 7.2)."""

    __tablename__ = "management_decisions"
    __table_args__ = (
        Index("idx_management_decisions_project", "project_id"),
        Index("idx_management_decisions_stage", "release_stage_id"),
        Index("idx_management_decisions_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    formulation: Mapped[str] = mapped_column(String(1000), nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    basis: Mapped[ManagementDecisionBasis] = mapped_column(
        Enum(
            ManagementDecisionBasis,
            name="management_decision_basis",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    basis_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[ManagementDecisionStatus] = mapped_column(
        Enum(
            ManagementDecisionStatus,
            name="management_decision_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=ManagementDecisionStatus.PROPOSED,
        server_default=text("'proposed'"),
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    implemented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
