"""Порты журнала вызовов LLM (T16): чтение и запись."""

from abc import ABC, abstractmethod
from uuid import UUID

from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.value_objects.enums import LLMCallOutcome


class LLMCallLogRepository(ABC):
    """Порт журнала вызовов LLM (только метаданные)."""

    @abstractmethod
    async def append(self, entry: LLMCallLog) -> LLMCallLog:
        """Добавить запись (append-only; без merge/update)."""

    @abstractmethod
    async def list_page(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[LLMCallLog]:
        """Страница журнала: сортировка created_at DESC, id DESC (стабильная)."""

    @abstractmethod
    async def count(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
    ) -> int:
        """Число строк по тем же фильтрам (без limit/offset)."""


class LLMCallLogRecorder(ABC):
    """Приёмник записи журнала (владеет собственной транзакцией записи)."""

    @abstractmethod
    async def record(self, entry: LLMCallLog) -> None:
        """Сохранить запись журнала; после возврата запись зафиксирована в БД."""
