"""Доменная сущность AgentToolAudit — аудит сервисных инструментов GIP.

Пишется маршрутами `/api/agent-gateway/agent-tools/*` (вызовы инструментов
со стороны СОД): кто (сервисный субъект/`jti`), что (инструмент, операция,
сущность), проект, `approval_id` для пишущих вызовов, статус и код ошибки.
Без секретов: ключ идемпотентности хранится только SHA-256, ответ — снимок
DTO задачи (без токенов/заголовков).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4


@dataclass
class AgentToolAudit:
    """Запись аудита вызова инструмента GIP."""

    project_id: UUID
    tool: str
    operation: str  # "read" | "write"
    status: str  # "ok" | "replayed" | "error"
    actor: str  # subject сервисного токена (кто)
    token_jti: UUID | None = None
    scope: str | None = None
    approval_id: str | None = None
    idempotency_key_hash: str | None = None
    request_hash: str | None = None
    entity_type: str | None = None
    entity_id: UUID | None = None
    error_code: str | None = None
    details: dict[str, Any] | None = None
    response: dict[str, Any] | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
