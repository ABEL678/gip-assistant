"""Модель PresentationOutcome (таблица presentation_outcomes, шаг 5.3).

Append-only факт К5: `remarks`/`raw` — копия входа, без правок.
`remark_actions` — мост «замечание ↔ созданный объект» (внутренние UUID
остаются только в БД и в обмен не выходят).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    PresentationOutcomeStatus,
)


class PresentationOutcomeModel(Base, TimestampMixin):
    """Протокол предъявления комплекта (исход и замечания как есть)."""

    __tablename__ = "presentation_outcomes"
    __table_args__ = (
        Index(
            "uq_presentation_outcomes_idempotency",
            "source",
            "external_id",
            "payload_version",
            unique=True,
        ),
        Index(
            "idx_presentation_outcomes_stage",
            "release_stage_id",
            "presented_at",
        ),
        Index("idx_presentation_outcomes_outcome", "outcome"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    increment_external_id: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
    outcome: Mapped[PresentationOutcomeStatus] = mapped_column(
        Enum(
            PresentationOutcomeStatus,
            name="presentation_outcome_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    presented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    remarks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    backlog_item_external_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    remark_actions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    source: Mapped[ExternalIdSource] = mapped_column(
        Enum(
            ExternalIdSource,
            name="external_id_source",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=ExternalIdSource.SOD,
        server_default=text("'sod'"),
    )
    payload_version: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
