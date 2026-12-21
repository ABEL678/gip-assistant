"""SQLAlchemy-реализация TaskRepository."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.task_mapping import (
    fetch_premise_ids,
    fetch_premise_ids_batch,
    to_domain,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import TaskRepository
from backend.src.domain.value_objects.enums import TaskStatus, status_for_write
from backend.src.domain.value_objects.timeline_window import TIMELINE_TZ_NAME


class SqlAlchemyTaskRepository(TaskRepository):
    """Репозиторий задач на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, task_id: UUID) -> Task | None:
        stmt = select(TaskModel).where(TaskModel.id == task_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        premise_ids = (
            await fetch_premise_ids(self._session, model.id)
            if model.is_rfi
            else []
        )
        return to_domain(model, premise_ids=premise_ids)

    async def get_by_project(
        self,
        project_id: UUID,
        limit: int = 500,
        offset: int = 0,
        status: TaskStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[Task]:
        """Задачи проекта; статус читается терпимо (решение M-3).

        Фильтр по конкретному статусу отбрасывает строки с нераспознанным
        статусом (в БД он `NULL`): они не относятся ни к одному статусу
        перечня. Общий список такие строки показывает — иначе дефект данных
        нечем найти.

        Окно дат применяется **в SQL до `limit`**: сначала из БД приходят
        только задачи, пересекающие окно, и лишь потом список усекается.
        Порядок важен: если усечь раньше, задачи окна, стоящие после предела
        по `sort_order, created_at`, пропадают молча, а страница показывает
        ложное «в окне задач нет» (MAJOR-1 аудита 15.12.2026).

        День начала полосы — `date(created_at AT TIME ZONE TIMELINE_TZ_NAME)`,
        та же зона, что и у `start_date` в домене.
        """
        stmt = select(TaskModel).where(TaskModel.project_id == project_id)
        if status is not None:
            stmt = stmt.where(TaskModel.status == status)
        if date_from is not None or date_to is not None:
            band_start = func.date(
                func.timezone(TIMELINE_TZ_NAME, TaskModel.created_at)
            )
            band_end = func.coalesce(TaskModel.deadline, band_start)
            if date_from is not None:
                stmt = stmt.where(band_end >= date_from)
            if date_to is not None:
                stmt = stmt.where(band_start <= date_to)
        stmt = stmt.order_by(TaskModel.sort_order, TaskModel.created_at).limit(
            limit
        ).offset(offset)
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def get_by_pair(
        self,
        project_id: UUID,
        from_section: str,
        to_section: str,
    ) -> list[Task]:
        """Задачи конкретной пары (from_section → to_section).

        Сортировка: сначала просроченные (по возрастанию дедлайна),
        потом без дедлайна, потом остальные.
        """
        stmt = (
            select(TaskModel)
            .where(
                TaskModel.project_id == project_id,
                TaskModel.section_code == from_section,
                TaskModel.to_section_code == to_section,
            )
            .order_by(
                TaskModel.deadline.is_(None),  # False (есть дедлайн) — раньше
                TaskModel.deadline.asc(),
                TaskModel.created_at.asc(),
            )
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def get_overdue(self, as_of: date | None = None) -> list[Task]:
        as_of = as_of or date.today()
        stmt = select(TaskModel).where(
            TaskModel.deadline < as_of,
            TaskModel.status.notin_([TaskStatus.DONE, TaskStatus.CANCELLED]),
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def get_upcoming(self, days: int = 3) -> list[Task]:
        today = date.today()
        horizon = today + timedelta(days=days)
        stmt = select(TaskModel).where(
            TaskModel.deadline >= today,
            TaskModel.deadline <= horizon,
            TaskModel.status.notin_([TaskStatus.DONE, TaskStatus.CANCELLED]),
        )
        result = await self._session.execute(stmt)
        return await self._to_domains(result.scalars().all())

    async def save(self, task: Task) -> Task:
        model = self._to_model(task)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        premise_ids = (
            await fetch_premise_ids(self._session, merged.id)
            if merged.is_rfi
            else []
        )
        return to_domain(merged, premise_ids=premise_ids)

    async def bulk_save(self, tasks: list[Task]) -> list[Task]:
        models = [self._to_model(t) for t in tasks]
        self._session.add_all(models)
        await self._session.flush()
        for m in models:
            await self._session.refresh(m)  # ← НОВЫЙ ЦИКЛ
        return await self._to_domains(models)

    async def delete(self, task_id: UUID) -> None:
        stmt = delete(TaskModel).where(TaskModel.id == task_id)
        await self._session.execute(stmt)
        await self._session.flush()

    # ---------- Mapping ----------

    async def _to_domains(self, models: list[TaskModel]) -> list[Task]:
        """Смаппить список моделей, загрузив premise_ids одним запросом."""
        rfi_ids = [m.id for m in models if m.is_rfi]
        premise_map = await fetch_premise_ids_batch(self._session, rfi_ids)
        return [
            to_domain(m, premise_ids=premise_map.get(m.id, []))
            for m in models
        ]

    @staticmethod
    def _to_model(domain: Task) -> TaskModel:
        return TaskModel(
            id=domain.id,
            project_id=domain.project_id,
            title=domain.title,
            description=domain.description,
            # Строка с нераспознанным статусом не записывается: внятный отказ
            # с указанием строки и значения (M-3).
            status=status_for_write(
                TaskStatus,
                domain.status,
                domain.status_raw,
                field="tasks.status",
                object_label=f"задача {domain.id}",
            ),
            assignee_id=domain.assignee_id,
            deadline=domain.deadline,
            section_code=domain.section_code,
            to_section_code=domain.to_section_code,
            sort_order=domain.sort_order,
            source=domain.source,
            is_complex=domain.is_complex,
            decision_id=domain.decision_id,
            is_rfi=domain.is_rfi,
            rfi_cause_decision_id=domain.rfi_cause_decision_id,
            rfi_cause_goal_id=domain.rfi_cause_goal_id,
            rfi_due_date=domain.rfi_due_date,
            rfi_state=domain.rfi_state.value if domain.rfi_state is not None else None,
            source_proposal_id=domain.source_proposal_id,
            proposal_approved_by=domain.proposal_approved_by,
            proposal_approved_at=domain.proposal_approved_at,
        )
