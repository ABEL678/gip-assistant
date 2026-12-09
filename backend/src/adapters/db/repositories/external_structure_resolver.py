"""Адаптер проверки внутренних объектов для К1 вверх (шаг 5.2)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.backlog_item import BacklogItemModel
from backend.src.adapters.db.models.decision import DecisionModel
from backend.src.adapters.db.models.task import Task
from backend.src.domain.ports.external_structure_resolver import (
    ExternalStructureResolverPort,
)
from backend.src.domain.value_objects.enums import ExternalIdObjectType

_SUPPORTED_TYPES = frozenset(
    {
        ExternalIdObjectType.TASK,
        ExternalIdObjectType.BACKLOG_ITEM,
        ExternalIdObjectType.RFI,
        ExternalIdObjectType.DECISION,
    }
)


class SqlAlchemyExternalStructureResolver(ExternalStructureResolverPort):
    """Проверяет существование объекта по типу (без создания сущностей)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def exists(
        self,
        object_type: ExternalIdObjectType,
        object_id: UUID,
    ) -> bool:
        if object_type not in _SUPPORTED_TYPES:
            return False
        if object_type == ExternalIdObjectType.BACKLOG_ITEM:
            model = await self._session.get(BacklogItemModel, object_id)
            return model is not None
        if object_type == ExternalIdObjectType.DECISION:
            model = await self._session.get(DecisionModel, object_id)
            return model is not None
        if object_type == ExternalIdObjectType.TASK:
            model = await self._session.get(Task, object_id)
            return model is not None
        # RFI — Task с is_rfi = true.
        stmt = select(Task.id).where(
            Task.id == object_id, Task.is_rfi.is_(True)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None
