"""Модель BacklogItem (таблица backlog_items, шаг 5.1)."""

import uuid
from decimal import Decimal

from sqlalchemy import (
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import BacklogItemState


class BacklogItemModel(Base, TimestampMixin):
    """Элемент состава работ (след решения вниз)."""

    __tablename__ = "backlog_items"
    __table_args__ = (
        Index("idx_backlog_items_stage", "release_stage_id"),
        Index("idx_backlog_items_project", "project_id"),
        Index("idx_backlog_items_state", "state"),
        Index("idx_backlog_items_stage_order", "release_stage_id", "order_index"),
        Index("idx_backlog_items_section", "section_code"),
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
    estimate_norm_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[BacklogItemState] = mapped_column(
        Enum(
            BacklogItemState,
            name="backlog_item_state",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=BacklogItemState.DRAFT,
        server_default=text("'draft'"),
    )
    section_code: Mapped[str] = mapped_column(String(20), nullable=False)
    source_decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
