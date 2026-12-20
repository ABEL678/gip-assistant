"""Модель LLMCallLog (таблица llm_call_log, T16).

Только метаданные вызова: без промптов, ответов и ключей. Append-only.
"""

import uuid

from sqlalchemy import Enum, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


class LLMCallLogModel(Base, TimestampMixin):
    """Журнал вызовов LLM: только метаданные (T16)."""

    __tablename__ = "llm_call_log"
    __table_args__ = (
        Index("idx_llm_call_log_created_at", "created_at", "id"),
        Index("idx_llm_call_log_project_created", "project_id", "created_at"),
        Index("idx_llm_call_log_outcome_created", "outcome", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider: Mapped[LLMProvider | None] = mapped_column(
        Enum(
            LLMProvider,
            name="llm_provider",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sensitivity: Mapped[DataSecurityLevel | None] = mapped_column(
        Enum(
            DataSecurityLevel,
            name="data_security_level",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
    outcome: Mapped[LLMCallOutcome] = mapped_column(
        Enum(
            LLMCallOutcome,
            name="llm_call_outcome",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
