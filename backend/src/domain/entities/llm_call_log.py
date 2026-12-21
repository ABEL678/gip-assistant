"""Доменная сущность LLMCallLog — запись журнала вызова LLM (G-B02, FR-9/FR-24).

Журнал append-only: в нём только метаданные вызова (кто/что/сколько/статус),
без сырых prompt/response/ключей. Токены и стоимость честно `None`/`unknown`,
если провайдер их не вернул или тариф не настроен.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    LLMCallCostStatus,
    LLMCallStatus,
)


@dataclass
class LLMCallLog:
    """Одна попытка вызова LLM (успех, ошибка, отказ или остановка)."""

    correlation_id: str
    purpose: str = "unspecified"
    project_id: UUID | None = None
    task_id: UUID | None = None
    provider: str | None = None
    model: str | None = None
    classification: str | None = None
    prompt_version: str | None = None
    skill_version: str | None = None
    step: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cost_est: Decimal | None = None
    cost_status: LLMCallCostStatus = LLMCallCostStatus.UNKNOWN
    latency_ms: int = 0
    status: LLMCallStatus = LLMCallStatus.SUCCESS
    policy: str | None = None
    reason_code: str | None = None
    error_code: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
