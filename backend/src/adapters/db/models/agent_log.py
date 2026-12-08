"""Модель AgentLogModel (таблица agent_logs, 6.12e).

Журнал действий агентов (RULES.md §12.5.5, DOMAIN.md §9.2).
"""

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin


class AgentLogModel(Base, TimestampMixin):
    """Запись журнала агента."""

    __tablename__ = "agent_logs"
    __table_args__ = (
        Index("idx_agent_logs_project_created", "project_id", "created_at"),
        Index("idx_agent_logs_entity", "entity_type", "entity_id"),
        Index("idx_agent_logs_agent", "agent_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    result: Mapped[str] = mapped_column(
        String(20), nullable=False, default="success"
    )
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    evidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
