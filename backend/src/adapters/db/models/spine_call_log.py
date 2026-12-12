"""Модель SpineCallLog (таблица spine_call_log, шаг 5.1).

Каркас журнала вызовов спайна (К1–К5). `external_ids` — только
идентификаторы обмена (`ExternalIdLink.external_id`), внутренние UUID
в журнал не пишутся (§4 плана).
"""

import uuid
from typing import Any

from sqlalchemy import Enum, Index, Integer, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)


class SpineCallLogModel(Base, TimestampMixin):
    """Запись журнала вызова спайна."""

    __tablename__ = "spine_call_log"
    __table_args__ = (
        Index(
            "idx_spine_call_log_external_ids",
            "external_ids",
            postgresql_using="gin",
        ),
        Index("idx_spine_call_log_contract", "contract", "created_at"),
        Index("idx_spine_call_log_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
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
    direction: Mapped[SpineDirection] = mapped_column(
        Enum(
            SpineDirection,
            name="spine_direction",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    external_ids: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    status: Mapped[SpineCallStatus] = mapped_column(
        Enum(
            SpineCallStatus,
            name="spine_call_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    payload_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    http_status: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
