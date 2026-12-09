"""Модель ReleaseStageResult (таблица release_stage_results, M:N, шаг 5.1)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class ReleaseStageResultModel(Base):
    """Связь ReleaseStage ↔ Result (M:N)."""

    __tablename__ = "release_stage_results"
    __table_args__ = (
        Index("idx_release_stage_results_result", "result_id"),
    )

    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        primary_key=True,
    )
    result_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("results.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
