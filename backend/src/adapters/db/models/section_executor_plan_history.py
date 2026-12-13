"""Модель SectionExecutorPlanHistory (`section_executor_plan_history`).

Append-only история решений руководителя раздела — по образцу
`task_status_history` (`task_status_history.py`): строка на каждое изменение,
кто/когда/что было и что стало. Править и удалять историю нельзя (как и
историю статусов задач): она — основание для вопроса «почему субподряд вырос».

Хранится **снимок объёма** (`norm_hours_volume`), по которому решение
проверялось: объём приходит из К4 и меняется от снимка к снимку, поэтому без
снимка история переставала бы объяснять собственные числа.

`action` — строка с CheckConstraint (`created`/`updated`), а не PG-enum: как у
`project_members.role_in_project`, перечень короткий и меняется вместе с кодом.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class SectionExecutorPlanHistoryModel(Base):
    """Строка истории решения по разделу (append-only)."""

    __tablename__ = "section_executor_plan_history"
    __table_args__ = (
        CheckConstraint(
            "action IN ('created', 'updated')",
            name="ck_section_executor_plan_history_action_valid",
        ),
        Index(
            "ix_section_executor_plan_history_plan",
            "plan_id",
            "changed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("section_executor_plans.id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    #: `NULL` у первой записи (`created`): «было» ещё не существовало.
    old_own_hours: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    old_subcontract_hours: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    new_own_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    new_subcontract_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    norm_hours_volume: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
