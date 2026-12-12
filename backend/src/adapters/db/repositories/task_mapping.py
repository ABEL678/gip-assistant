"""Общий маппинг Task-модели в домен и загрузка premise_ids.

Вынесено из `task_repo.py`, чтобы `rfi_repository.py` не использовал
private-члены `SqlAlchemyTaskRepository` и чтобы premise_ids грузились
батчем (без N+1) в обоих репозиториях.
"""

from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.document import DocumentModel
from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import (
    RfiState,
    TaskStatus,
    enum_from_db,
)


async def fetch_premise_ids(
    session: AsyncSession, task_id: UUID
) -> list[UUID]:
    """Premise ID одного RFI через цепочку: Task → Document → Premise.

    SELECT premise.id FROM premises
    JOIN documents ON premises.source_document_id = documents.id
    WHERE documents.rfi_id = :task_id
    """
    stmt = (
        select(PremiseModel.id)
        .join(DocumentModel, PremiseModel.source_document_id == DocumentModel.id)
        .where(DocumentModel.rfi_id == task_id)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def fetch_premise_ids_batch(
    session: AsyncSession, task_ids: list[UUID]
) -> dict[UUID, list[UUID]]:
    """Premise ID для набора RFI одним запросом (батч вместо N+1).

    Args:
        session: сессия БД.
        task_ids: UUID RFI-задач.

    Returns:
        Отображение task_id → список premise_id (пустые не попадают в словарь).
    """
    if not task_ids:
        return {}

    stmt = (
        select(DocumentModel.rfi_id, PremiseModel.id)
        .join(DocumentModel, PremiseModel.source_document_id == DocumentModel.id)
        .where(DocumentModel.rfi_id.in_(task_ids))
    )
    result = await session.execute(stmt)

    grouped: dict[UUID, list[UUID]] = defaultdict(list)
    for task_id, premise_id in result.all():
        grouped[task_id].append(premise_id)
    return dict(grouped)


def to_domain(model: TaskModel, premise_ids: list[UUID] | None = None) -> Task:
    """Смаппить модель Task в доменную сущность."""
    return Task(
        id=model.id,
        project_id=model.project_id,
        title=model.title,
        description=model.description,
        status=enum_from_db(
            TaskStatus,
            model.status,
            field="tasks.status",
            object_label=f"задача {model.id}",
        ),
        assignee_id=model.assignee_id,
        deadline=model.deadline,
        section_code=model.section_code,
        to_section_code=model.to_section_code,
        sort_order=model.sort_order,
        source=model.source,
        is_complex=model.is_complex,
        decision_id=model.decision_id,
        is_rfi=model.is_rfi,
        rfi_cause_decision_id=model.rfi_cause_decision_id,
        rfi_cause_goal_id=model.rfi_cause_goal_id,
        rfi_due_date=model.rfi_due_date,
        rfi_state=(
            RfiState(model.rfi_state) if model.rfi_state is not None else None
        ),
        premise_ids=premise_ids if premise_ids is not None else [],
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
