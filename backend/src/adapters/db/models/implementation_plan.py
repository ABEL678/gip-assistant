"""Модели ImplementationPlan и ImplementationPlanItem (шаг 5.2)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import ImplementationPlanStatus


class ImplementationPlanModel(Base, TimestampMixin):
    """Реализационный план решения (версия следа)."""

    __tablename__ = "implementation_plans"
    __table_args__ = (
        UniqueConstraint(
            "management_decision_id",
            "version",
            name="uq_implementation_plans_decision_version",
        ),
        Index("idx_implementation_plans_decision", "management_decision_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    management_decision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("management_decisions.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    status: Mapped[ImplementationPlanStatus] = mapped_column(
        Enum(
            ImplementationPlanStatus,
            name="implementation_plan_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=ImplementationPlanStatus.DRAFT,
        server_default=text("'draft'"),
    )
    payload_version: Mapped[str] = mapped_column(String(50), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ImplementationPlanItemModel(Base, TimestampMixin):
    """Строка реализационного следа (план-период + часы + DoD)."""

    __tablename__ = "implementation_plan_items"
    __table_args__ = (
        UniqueConstraint(
            "implementation_plan_id",
            "backlog_item_id",
            name="uq_implementation_plan_items_plan_item",
        ),
        Index("idx_implementation_plan_items_plan", "implementation_plan_id"),
        Index("idx_implementation_plan_items_item", "backlog_item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    implementation_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("implementation_plans.id", ondelete="CASCADE"),
        nullable=False,
    )
    backlog_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("backlog_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    plan_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    man_hours: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    priority: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    dod_criteria: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    order_index: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
