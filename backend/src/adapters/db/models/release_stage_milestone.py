"""Модель ReleaseStageMilestone (таблица release_stage_milestones, шаг 5.1)."""

import uuid
from datetime import date

from sqlalchemy import Date, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import MilestoneType


class ReleaseStageMilestoneModel(Base, TimestampMixin):
    """Веха релиз-этапа: приёмка или экспертиза."""

    __tablename__ = "release_stage_milestones"
    __table_args__ = (
        Index("idx_release_stage_milestones_stage", "release_stage_id"),
        Index("idx_release_stage_milestones_planned", "planned_date"),
        Index(
            "uq_release_stage_milestones_spine_external_id",
            "spine_external_id",
            unique=True,
            postgresql_where=text("spine_external_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    formulation: Mapped[str] = mapped_column(String(500), nullable=False)
    milestone_type: Mapped[MilestoneType] = mapped_column(
        Enum(
            MilestoneType,
            name="milestone_type",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    planned_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    spine_external_id: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
