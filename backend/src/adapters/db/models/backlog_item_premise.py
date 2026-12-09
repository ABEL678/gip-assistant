"""Модель BacklogItemPremise (таблица backlog_item_premises, M:N, шаг 5.1)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class BacklogItemPremiseModel(Base):
    """Связь BacklogItem ↔ Premise (M:N), «вводная → элемент»."""

    __tablename__ = "backlog_item_premises"
    __table_args__ = (
        Index("idx_backlog_item_premises_premise", "premise_id"),
    )

    backlog_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("backlog_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    premise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("premises.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
