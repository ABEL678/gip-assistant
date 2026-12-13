"""Модель StageProgress (таблица stage_progress, шаг 5.3).

Append-only снимок факта К3/К4. Ключ идемпотентности —
`uq_stage_progress_idempotency` (`contract`, `source`, `external_id`,
`payload_version`): повторный pull того же ответа не создаёт дублей.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    IncrementStatus,
    SpineContract,
)


class StageProgressModel(Base, TimestampMixin):
    """Снимок факта К3 (статусы комплектов) / К4 (скорость и прогноз)."""

    __tablename__ = "stage_progress"
    __table_args__ = (
        Index(
            "uq_stage_progress_idempotency",
            "contract",
            "source",
            "external_id",
            "payload_version",
            unique=True,
        ),
        Index(
            "idx_stage_progress_stage",
            "release_stage_id",
            "contract",
            "received_at",
        ),
        Index("idx_stage_progress_external", "release_stage_id", "external_id"),
        Index("idx_stage_progress_forecast", "forecast_acceptance_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    contract: Mapped[SpineContract] = mapped_column(
        Enum(
            SpineContract,
            name="spine_contract",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    increment_status: Mapped[IncrementStatus | None] = mapped_column(
        Enum(
            IncrementStatus,
            name="increment_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=True,
    )
    status_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    norm_hours_accepted: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    norm_hours_total: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    burnup: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    increments: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    backlog_item_external_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    forecast_acceptance_date: Mapped[date | None] = mapped_column(
        Date, nullable=True
    )
    forecast_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    plan_deviation_norm_hours: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True
    )
    plan_deviation_days: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
    # Отчёт о покрытии разделов К3 (§5.8, ред. 2.1): заполняется только у
    # строки-снимка этапа. `section_coverage` — nullable JSONB: `null` при
    # `coverage_applied=false` (пустой список означал бы «считали, строк нет»).
    coverage_applied: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True
    )
    section_scope: Mapped[list[str] | None] = mapped_column(
        JSONB, nullable=True
    )
    section_coverage: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, nullable=True
    )
    uncovered_sections: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    out_of_scope_waves: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
    # Полнота снимка К4: пустой/частичный конверт помечается явно, чтобы UI
    # объяснил причину вместо пустой панели. `completeness` — метаданные
    # ответа СОД как есть (причина, `not_implemented`, `approximation`, `basis`).
    data_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    completeness: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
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
