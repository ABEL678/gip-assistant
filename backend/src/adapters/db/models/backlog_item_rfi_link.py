"""Модель BacklogItemRfiLink (таблица backlog_item_rfi_links, шаг 5.3).

Связь элемента состава работ с RFI-задачей и типом SLA. UNIQUE-пара
(`backlog_item_id`, `rfi_task_id`) — идемпотентная привязка.
"""

import uuid

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin


class BacklogItemRfiLinkModel(Base, TimestampMixin):
    """SLA-зависимость «элемент состава ↔ RFI»."""

    __tablename__ = "backlog_item_rfi_links"
    __table_args__ = (
        UniqueConstraint(
            "backlog_item_id",
            "rfi_task_id",
            name="uq_backlog_item_rfi_links_pair",
        ),
        Index("idx_backlog_item_rfi_links_item", "backlog_item_id"),
        Index("idx_backlog_item_rfi_links_rfi", "rfi_task_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    backlog_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("backlog_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    rfi_task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    sla_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="response", server_default="response"
    )
    affects_forecast: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    impact_days: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
