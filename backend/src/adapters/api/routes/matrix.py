"""Роуты матрицы смежников (ТЗ 3.0, раздел 5.2.2).

GET   /api/projects/{id}/matrix           — матрица проекта
POST  /api/projects/{id}/matrix/generate  — автогенерация
GET   /api/projects/{id}/priority-matrix  — проекция Эйзенхауэра (read-only)
GET   /api/cross-tasks/{id}               — детали ячейки
PATCH /api/cross-tasks/{id}               — изменение статуса
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CrossTaskRepoDep,
    MatrixServiceDep,
    PriorityMatrixServiceDep,
    ProjectRepoDep,
)
from backend.src.application.dto.cross_task import (
    CrossTaskRead,
    CrossTaskUpdate,
)
from backend.src.application.dto.priority_matrix import (
    PriorityMatrixEntryRead,
    PriorityMatrixRead,
)
from backend.src.domain.services.priority_matrix_service import (
    PRIORITY_MATRIX_URGENT_WORKING_DAYS,
)

router = APIRouter(
    prefix="/api",
    tags=["matrix"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.get(
    "/projects/{project_id}/matrix",
    response_model=list[CrossTaskRead],
    summary="Матрица смежников проекта",
)
async def get_matrix(
    project_id: UUID,
    cross_task_repo: CrossTaskRepoDep,
) -> list[CrossTaskRead]:
    """Вернуть все ячейки матрицы проекта."""
    cross_tasks = await cross_task_repo.get_by_project(project_id)
    return [CrossTaskRead.model_validate(ct, from_attributes=True) for ct in cross_tasks]


@router.get(
    "/projects/{project_id}/priority-matrix",
    response_model=PriorityMatrixRead,
    summary="Матрица Эйзенхауэра: важность × срочность (read-only проекция)",
)
async def get_priority_matrix(
    project_id: UUID,
    service: PriorityMatrixServiceDep,
) -> PriorityMatrixRead:
    """Проекция важности и срочности задач проекта (шаг 1.4 плана методик).

    Ручного ввода квадранта нет: важность — `priority <= 2` или связь с целью
    высокого приоритета; срочность — просрочка, срок ≤ N рабочих дней
    (порог в ответе) или блокирующий RFI. Доступ — под теми же guard'ами, что
    у матрицы смежников (JWT + изоляция проекта + роль).
    """
    entries = await service.build(project_id)
    return PriorityMatrixRead(
        project_id=project_id,
        urgent_working_days=PRIORITY_MATRIX_URGENT_WORKING_DAYS,
        entries=[
            PriorityMatrixEntryRead(
                task_id=entry.task_id,
                title=entry.title,
                importance=entry.importance,
                urgency=entry.urgency,
                quadrant=entry.quadrant,
                priority=entry.priority,
                deadline=entry.deadline,
                reasons=entry.reasons,
            )
            for entry in entries
        ],
    )


@router.post(
    "/projects/{project_id}/matrix/generate",
    summary="Автогенерация матрицы смежников",
)
async def generate_matrix(
    project_id: UUID,
    project_repo: ProjectRepoDep,
    service: MatrixServiceDep,
) -> dict:
    """Сгенерировать матрицу для всех разделов проекта.

    Алгоритм:
    1. Собирает все уникальные `section_code` из задач проекта.
    2. Для каждой пары разделов (from → to), где from ≠ to,
       создаёт `CrossTask`, если её ещё нет.
    3. Возвращает количество созданных ячеек.
    """
    project = await project_repo.get_by_id(project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found",
        )

    created = await service.generate_matrix(project_id)

    return {
        "project_id": str(project_id),
        "cross_tasks_created": created,
    }


@router.get(
    "/cross-tasks/{cross_task_id}",
    response_model=CrossTaskRead,
    summary="Ячейка матрицы по ID",
)
async def get_cross_task(
    cross_task_id: UUID,
    repo: CrossTaskRepoDep,
) -> CrossTaskRead:
    cross_task = await repo.get_by_id(cross_task_id)
    if cross_task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CrossTask {cross_task_id} not found",
        )
    return CrossTaskRead.model_validate(cross_task, from_attributes=True)


@router.patch(
    "/cross-tasks/{cross_task_id}",
    response_model=CrossTaskRead,
    summary="Обновить ячейку матрицы",
)
async def update_cross_task(
    cross_task_id: UUID,
    payload: CrossTaskUpdate,
    repo: CrossTaskRepoDep,
) -> CrossTaskRead:
    cross_task = await repo.get_by_id(cross_task_id)
    if cross_task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CrossTask {cross_task_id} not found",
        )

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(cross_task, field, value)

    saved = await repo.save(cross_task)
    return CrossTaskRead.model_validate(saved, from_attributes=True)
