"""Модель Task (таблица tasks)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import RfiState, TaskStatus


class Task(Base, TimestampMixin):
    """Задача (см. ТЗ 4.3, раздел 4.3)."""

    __tablename__ = "tasks"
    __table_args__ = (
        Index("idx_tasks_project", "project_id"),
        Index("idx_tasks_status", "status"),
        Index("idx_tasks_deadline", "deadline"),
        Index("idx_tasks_section", "section_code"),
        Index("idx_tasks_to_section", "to_section_code"),
        Index("idx_tasks_decision", "decision_id"),
        Index("idx_tasks_rfi_due_date", "rfi_due_date", postgresql_where=text("is_rfi = true")),
        Index(
            "idx_tasks_rfi_cause_decision",
            "rfi_cause_decision_id",
            postgresql_where=text("is_rfi = true"),
        ),
        Index(
            "idx_tasks_rfi_cause_goal", "rfi_cause_goal_id", postgresql_where=text("is_rfi = true")
        ),
        Index("idx_tasks_is_rfi", "is_rfi", postgresql_where=text("is_rfi = true")),
        # «Один открытый RFI на причину» — гарантия уровня БД (И-4 аудита):
        # два параллельных подтверждения предложения не создадут дубль.
        # Открытый = `rfi_state` не в терминальных (closed/registered);
        # при `is_rfi=true` колонка NOT NULL (ck_tasks_rfi_state).
        Index(
            "uq_tasks_rfi_open_cause_goal",
            "rfi_cause_goal_id",
            unique=True,
            postgresql_where=text(
                "is_rfi = true AND rfi_cause_goal_id IS NOT NULL"
                " AND rfi_state NOT IN ('closed', 'registered')"
            ),
        ),
        Index(
            "uq_tasks_rfi_open_cause_decision",
            "rfi_cause_decision_id",
            unique=True,
            postgresql_where=text(
                "is_rfi = true AND rfi_cause_decision_id IS NOT NULL"
                " AND rfi_state NOT IN ('closed', 'registered')"
            ),
        ),
        CheckConstraint(
            "(is_rfi = false) OR (rfi_cause_decision_id IS NOT NULL OR rfi_cause_goal_id IS NOT NULL)",
            name="ck_tasks_rfi_cause",
        ),
        CheckConstraint(
            "(is_rfi = false AND rfi_state IS NULL) OR (is_rfi = true AND rfi_state IS NOT NULL)",
            name="ck_tasks_rfi_state",
        ),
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
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # nullable=True: миграция 848492512dbf сводит нераспознанное значение к
    # NULL (решение владельца M-3, шаг 0 миграции); запись без статуса
    # закрыта в репозитории (`enums.status_for_write`).
    status: Mapped[TaskStatus | None] = mapped_column(
        Enum(
            TaskStatus,
            name="task_status",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
        default=TaskStatus.NOT_STARTED,
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("executors.id"),
        nullable=True,
    )
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    section_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    to_section_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    is_complex: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_rfi: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    rfi_cause_decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    rfi_cause_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("goals.id", ondelete="SET NULL"),
        nullable=True,
    )
    rfi_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rfi_state: Mapped[RfiState | None] = mapped_column(
        Enum(
            RfiState,
            name="rfi_state",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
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
