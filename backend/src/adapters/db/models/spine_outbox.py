"""Модель SpineOutboxEntry (таблица spine_outbox, шаг 5.2)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    SpineContract,
    SpineDirection,
    SpineOutboxStatus,
)


class SpineOutboxModel(Base, TimestampMixin):
    """Недоставленный вызов спайна (очередь + ретраи с лимитом)."""

    __tablename__ = "spine_outbox"
    __table_args__ = (
        Index("uq_spine_outbox_call_key", "call_key", unique=True),
        Index("idx_spine_outbox_due", "status", "next_attempt_at"),
        Index("idx_spine_outbox_contract", "contract", "created_at"),
        Index(
            "idx_spine_outbox_external_ids",
            "external_ids",
            postgresql_using="gin",
        ),
        Index("idx_spine_outbox_decision", "management_decision_id"),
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
        default=SpineDirection.TO_SOD,
        server_default=text("'to_sod'"),
    )
    method: Mapped[str] = mapped_column(
        String(10), nullable=False, default="POST", server_default=text("'POST'")
    )
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    payload_version: Mapped[str] = mapped_column(String(50), nullable=False)
    call_key: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(
        String(10), nullable=False, default="all", server_default=text("'all'")
    )
    external_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    management_decision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("management_decisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    implementation_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("implementation_plans.id", ondelete="SET NULL"),
        nullable=True,
    )
    registry_updates: Mapped[list[dict] | None] = mapped_column(
        JSONB, nullable=True
    )
    status: Mapped[SpineOutboxStatus] = mapped_column(
        Enum(
            SpineOutboxStatus,
            name="spine_outbox_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=SpineOutboxStatus.PENDING,
        server_default=text("'pending'"),
    )
    attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default=text("5")
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_http_status: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
