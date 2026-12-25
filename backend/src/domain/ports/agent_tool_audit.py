"""Порт репозитория аудита сервисных инструментов GIP (`agent_tools`)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from backend.src.domain.entities.agent_tool_audit import AgentToolAudit


class AgentToolAuditRepository(ABC):
    """Append-only журнал вызовов инструментов GIP + поиск по ключу идемпотентности."""

    @abstractmethod
    async def add(self, entry: AgentToolAudit) -> AgentToolAudit:
        """Дописать запись (INSERT, без merge)."""

    @abstractmethod
    async def find_by_idempotency_key(
        self, project_id: UUID, key_hash: str
    ) -> AgentToolAudit | None:
        """Найти успешную пишущую запись по SHA-256 ключа в пределах проекта."""
