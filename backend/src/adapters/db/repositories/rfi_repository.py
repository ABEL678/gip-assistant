"""SQLAlchemy-реализация RfiRepository."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.task_mapping import (
    fetch_premise_ids,
    fetch_premise_ids_batch,
    to_domain,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import RfiRepository
from backend.src.domain.value_objects.enums import RfiState


class SqlAlchemyRfiRepository(RfiRepository):
    """Репозиторий RFI (Task с is_rfi=true) на SQLAlchemy.

    Маппинг и premise_ids — общие хелперы `task_mapping` (без private-членов
    SqlAlchemyTaskRepository); списки грузят premise_ids батчем.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_rfis_by_project(self, project_id: UUID) -> list[Task]:
        """Все RFI проекта (is_rfi=true)."""
        stmt = (
            select(TaskModel)
            .where(TaskModel.project_id == project_id, TaskModel.is_rfi == True)  # noqa: E712
            .order_by(TaskModel.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def get_rfi_by_id(self, id: UUID) -> Task | None:
        """Найти RFI по ID."""
        stmt = select(TaskModel).where(
            TaskModel.id == id,
            TaskModel.is_rfi == True,  # noqa: E712
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        premise_ids = await fetch_premise_ids(self._session, model.id)
        return to_domain(model, premise_ids=premise_ids)

    async def list_by_cause_decision(self, decision_id: UUID) -> list[Task]:
        """RFI, созданные по решению."""
        stmt = (
            select(TaskModel)
            .where(
                TaskModel.rfi_cause_decision_id == decision_id,
                TaskModel.is_rfi == True,  # noqa: E712
            )
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def list_by_cause_goal(self, goal_id: UUID) -> list[Task]:
        """RFI, созданные по цели."""
        stmt = (
            select(TaskModel)
            .where(
                TaskModel.rfi_cause_goal_id == goal_id,
                TaskModel.is_rfi == True,  # noqa: E712
            )
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def list_overdue(
        self, today: date, project_id: UUID
    ) -> list[Task]:
        """Просроченные RFI проекта (rfi_due_date < today AND rfi_state NOT IN (closed, registered))."""
        stmt = (
            select(TaskModel)
            .where(
                TaskModel.project_id == project_id,
                TaskModel.is_rfi == True,  # noqa: E712
                TaskModel.rfi_due_date < today,
                TaskModel.rfi_state.notin_([RfiState.CLOSED, RfiState.REGISTERED]),
            )
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    # ---------- Mapping ----------

    async def _to_domains(self, models: list[TaskModel]) -> list[Task]:
        """Смаппить список RFI, загрузив premise_ids одним запросом."""
        premise_map = await fetch_premise_ids_batch(
            self._session, [m.id for m in models]
        )
        return [
            to_domain(m, premise_ids=premise_map.get(m.id, []))
            for m in models
        ]
