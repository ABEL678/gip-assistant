"""Доменная сущность ToolCallLog (G-B04, FR-21/FR-24, И8).

Append-only журнал вызовов MCP Tool. Хранит только метаданные: субъект,
проект, профиль, Tool, scopes/решение, статус, длительность, объём/хэш/краткую
сводку аргументов, код/причину ошибки. Дословные `title`/`message`/текст RFI
и ПД не хранятся.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.mcp_security import (
    ToolCallDecision,
    ToolCallStatus,
)


@dataclass
class ToolCallLog:
    """Одна запись журнала вызова Tool."""

    request_id: str
    tool: str
    decision: ToolCallDecision
    status: ToolCallStatus
    correlation_id: str | None = None
    subject_id: UUID | None = None
    subject_name: str | None = None
    token_jti: UUID | None = None
    project_id: UUID | None = None
    profile: str | None = None
    scopes: list[str] = field(default_factory=list)
    required_scope: str | None = None
    duration_ms: int = 0
    argument_bytes: int = 0
    argument_hash: str | None = None
    argument_summary: dict[str, Any] | None = None
    error_code: str | None = None
    reason: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
