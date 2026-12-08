"""AgentLogService — тонкая запись в журнал агента (шаг 4.3).

Отдельный сервис поверх существующего порта `AgentLogRepository` (шаг 4.2),
чтобы gateway-инструмент «уведомление» писал в `AgentLog` без изменения
`RfiService` и `RfiAgentService` (решение владельца 09.12.2026).

Домен чистый: без FastAPI / SQLAlchemy / Pydantic.
"""

from typing import Any
from uuid import UUID

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.ports.repositories import AgentLogRepository


class AgentLogService:
    """Запись действий агента в `AgentLog` (без бизнес-правил RFI)."""

    AGENT_NAME = "rfi_agent"
    ACTION_NOTIFY = "notify"

    def __init__(self, repository: AgentLogRepository) -> None:
        self._repository = repository

    async def record(
        self,
        *,
        action: str,
        agent_name: str = "rfi_agent",
        project_id: UUID | None = None,
        entity_type: str | None = None,
        entity_id: UUID | None = None,
        result: str = "success",
        error: str | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> AgentLogEntry:
        """Записать действие агента и вернуть сохранённую запись."""
        entry = AgentLogEntry(
            action=action,
            agent_name=agent_name,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            result=result,
            error=error,
            evidence=evidence,
        )
        return await self._repository.save(entry)
