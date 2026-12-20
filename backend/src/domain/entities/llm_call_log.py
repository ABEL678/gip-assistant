"""Доменная сущность LLMCallLog — журнал вызовов LLM (T16).

Только метаданные: текстов промпта, ответа и ключей в сущности нет.
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


@dataclass
class LLMCallLog:
    """Запись журнала вызова LLM (append-only, metadata-only, T16).

    `provider`/`model_name`/`sensitivity` — снимок на момент вызова:
    настройки и проект могут измениться или исчезнуть, история не
    переписывается. `outcome == ok` ⇒ `reason is None`.
    """

    project_id: UUID | None
    outcome: LLMCallOutcome
    provider: LLMProvider | None = None
    model_name: str | None = None
    sensitivity: DataSecurityLevel | None = None
    reason: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class LLMCallLogPage:
    """Страница журнала вызовов LLM (доменный результат чтения)."""

    items: list[LLMCallLog]
    total: int
    limit: int
    offset: int
