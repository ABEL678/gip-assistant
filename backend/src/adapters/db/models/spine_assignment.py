"""Модель SpineAssignment (таблица spine_assignment, пакет Г11).

Замороженный факт задания сверху (§3.7): момент решения `assigned_at` и тело
сообщения записываются **один раз** при создании задания и переиспользуются
при повторах. Без этого повтор после недоставленного ответа приносил бы в СОД
другой `payload_hash` при том же `external_id` → `409 idempotency_conflict`,
который человек читал бы как ложное расхождение (аудит Г11, B1).

`outcome` — разобранный исход ответа СОД, а не HTTP-статус: повтор гасится
только `applied`/`duplicate`, любой другой исход (включая `2xx` с непонятным
телом) оставляет задание открытым (аудит Г11, M2).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, Index, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.spine_assignment import (
    AssignmentKind,
    AssignmentOutcome,
)


class SpineAssignmentModel(Base, TimestampMixin):
    """Замороженный факт задания сверху (ключ — `external_id` §1.2)."""

    __tablename__ = "spine_assignment"
    __table_args__ = (
        Index("idx_spine_assignment_project", "project_code", "created_at"),
        Index("idx_spine_assignment_outcome", "outcome"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    external_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )
    project_code: Mapped[str] = mapped_column(String(50), nullable=False)
    kind: Mapped[AssignmentKind] = mapped_column(
        Enum(
            AssignmentKind,
            name="assignment_kind",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    #: Момент решения в ГИП — часть факта и хеша, поэтому не пересчитывается.
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    #: Тело §3.7, замороженное при создании задания (повтор отправляет его же).
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_version: Mapped[str] = mapped_column(String(50), nullable=False)
    outcome: Mapped[AssignmentOutcome | None] = mapped_column(
        Enum(
            AssignmentOutcome,
            name="assignment_outcome",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=True,
    )
    http_status: Mapped[int | None] = mapped_column(
        SmallInteger(), nullable=True
    )
