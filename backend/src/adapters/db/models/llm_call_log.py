"""Модель LLMCallLogModel (таблица llm_call_logs, G-B02, FR-9/FR-24).

Журнал вызовов LLM: одна строка на каждую попытку (успех, ошибка, отказ
светофора/политики, остановка). Хранятся только метаданные: кто/что/сколько/
статус. Сырые prompt, ответ провайдера и ключи НЕ хранятся.

`project_id`/`task_id` — без внешнего ключа осознанно: журнал должен
переживать удаление проекта/задачи (аудит и передача трасс в СОД).
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base
from backend.src.domain.value_objects.enums import (
    LLMCallCostStatus,
    LLMCallStatus,
)


class LLMCallLogModel(Base):
    """Запись журнала вызова LLM (append-only)."""

    __tablename__ = "llm_call_logs"
    __table_args__ = (
        Index("idx_llm_call_logs_project_created", "project_id", "created_at"),
        Index("idx_llm_call_logs_correlation", "correlation_id"),
        Index("idx_llm_call_logs_created", "created_at"),
        CheckConstraint("latency_ms >= 0", name="ck_llm_call_logs_latency_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="unspecified",
        server_default=text("'unspecified'"),
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Уровень конфиденциальности проекта на момент вызова (green/yellow/red);
    # NULL — не задан/неизвестен (такой вызов отклоняется светофором).
    classification: Mapped[str | None] = mapped_column(String(20), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    skill_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    step: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_est: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 6), nullable=True
    )
    cost_status: Mapped[LLMCallCostStatus] = mapped_column(
        Enum(
            LLMCallCostStatus,
            name="llm_call_cost_status",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
        default=LLMCallCostStatus.UNKNOWN,
        server_default=text("'unknown'"),
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[LLMCallStatus] = mapped_column(
        Enum(
            LLMCallStatus,
            name="llm_call_status",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    # Имя применённой политики/стража (например `llm_data_security`).
    policy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Машинный код исхода политики: allowed_local, red_external_forbidden, ...
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Машинный код технической ошибки/остановки: network_error, timeout, ...
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
