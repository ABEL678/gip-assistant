"""Доменная сущность AgentLogEntry (журнал действий агента).

RULES.md §12.5.5: каждое действие агента (предложение, запрос, изменение)
пишется в AgentLog — ГИП видит, кто, что, когда и на основе каких данных.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4


@dataclass
class AgentLogEntry:
    """Запись журнала агента."""

    # Обязательные
    action: str
    agent_name: str = "rfi_agent"

    # Кто и где
    actor_user_id: UUID | None = None  # пользователь, запустивший агента вручную
    project_id: UUID | None = None  # периметр агента

    # Объект действия
    entity_type: str | None = None  # "project" | "rfi"
    entity_id: UUID | None = None

    # Результат
    result: str = "success"  # success | partial | failed | skipped
    error: str | None = None
    evidence: dict[str, Any] | None = None  # на основе каких данных

    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
