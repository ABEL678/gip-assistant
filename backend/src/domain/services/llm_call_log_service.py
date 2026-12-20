"""Чтение журнала вызовов LLM для админ-API (T16)."""

from uuid import UUID

from backend.src.domain.entities.llm_call_log import LLMCallLogPage
from backend.src.domain.ports.llm_call_log import LLMCallLogRepository
from backend.src.domain.value_objects.enums import LLMCallOutcome


class LLMCallLogService:
    """Read-only сервис страницы журнала вызовов LLM."""

    def __init__(self, repo: LLMCallLogRepository) -> None:
        self._repo = repo

    async def list_calls(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> LLMCallLogPage:
        items = await self._repo.list_page(
            project_id=project_id,
            outcome=outcome,
            limit=limit,
            offset=offset,
        )
        total = await self._repo.count(project_id=project_id, outcome=outcome)
        return LLMCallLogPage(items=items, total=total, limit=limit, offset=offset)
