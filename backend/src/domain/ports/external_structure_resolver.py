"""Порт проверки существования внутреннего объекта для К1 вверх (5.2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from backend.src.domain.value_objects.enums import ExternalIdObjectType


class ExternalStructureResolverPort(ABC):
    """Проверяет, что внутренний объект указанного типа существует."""

    @abstractmethod
    async def exists(
        self,
        object_type: ExternalIdObjectType,
        object_id: UUID,
    ) -> bool:
        """True — объект найден; False — нет (ссылка не регистрируется)."""
