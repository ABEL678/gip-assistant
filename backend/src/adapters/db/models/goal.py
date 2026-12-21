"""Модель Goal (таблица goals)."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import GoalState, VerificationStatus

if TYPE_CHECKING:
    from backend.src.adapters.db.models.goal_premise import GoalPremiseModel


class GoalModel(Base, TimestampMixin):
    """Цель управления проектом (см. spec_week_1.md, §2)."""

    __tablename__ = "goals"
    __table_args__ = (
        Index("idx_goals_project", "project_id"),
        Index("idx_goals_state", "state"),
        Index("idx_goals_deadline", "deadline"),
        Index("idx_goals_verification_status", "verification_status"),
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
    formulation: Mapped[str] = mapped_column(String(1000), nullable=False)
    deadline: Mapped[str | None] = mapped_column(Date, nullable=True)
    responsible_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state: Mapped[str] = mapped_column(
        Enum(
            GoalState,
            name="goal_state",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
        default=GoalState.PLAN,
    )
    verification_status: Mapped[str] = mapped_column(
        Enum(
            VerificationStatus,
            name="verification_status",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
        default=VerificationStatus.REQUIRES_CHECK,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # След «утверждено из предложения» (G-B06): id предложения, кто/когда.
    source_proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    proposal_approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    proposal_approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    premise_links: Mapped[list["GoalPremiseModel"]] = relationship(
        "GoalPremiseModel",
        cascade="all, delete-orphan",
        back_populates="goal",
    )
