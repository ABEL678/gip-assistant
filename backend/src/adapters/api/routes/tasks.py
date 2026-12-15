"""Роуты задач.

GET   /api/projects/{id}/tasks        — список задач проекта
GET   /api/tasks/{id}                 — задача по ID
PATCH /api/tasks/{id}                 — inline-редактирование
GET   /api/tasks/{id}/roles           — RACI-роли задачи (A/C/I + R = assignee)
PUT   /api/tasks/{id}/roles           — замену ролей утверждает ГИП
GET   /api/cross-tasks/{id}/tasks     — задачи конкретной пары матрицы
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi import status as http_status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CrossTaskRepoDep,
    RaciServiceDep,
    TaskRepoDep,
)
from backend.src.application.dto.raci import (
    RaciAssignmentRead,
    RaciProposalRead,
    TaskRolesRead,
    TaskRolesReplace,
)
from backend.src.application.dto.task import (
    CrossTaskTaskRead,
    TaskRead,
    TaskUpdate,
)
from backend.src.domain.entities.raci_assignment import RaciInvariantError
from backend.src.domain.services.raci_service import (
    RaciRoleSpec,
    RaciTaskNotFoundError,
    TaskRolesView,
)
from backend.src.domain.value_objects.enums import TaskStatus

router = APIRouter(
    prefix="/api",
    tags=["tasks"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.get(
    "/projects/{project_id}/tasks",
    response_model=list[TaskRead],
    summary="Список задач проекта",
)
async def list_tasks(
    project_id: UUID,
    repo: TaskRepoDep,
    limit: int = 500,
    offset: int = 0,
    status: TaskStatus | None = None,
) -> list[TaskRead]:
    """Список задач; статус читается терпимо (решение владельца M-3).

    Строка с нераспознанным `tasks.status` приходит в общем списке с
    `status=null` и фактическим кодом в `status_raw` (ответ не падает).
    Фильтр `?status=<член TaskStatus>` такие строки не показывает: они не
    относятся ни к одному статусу перечня.
    """
    tasks = await repo.get_by_project(
        project_id, limit=limit, offset=offset, status=status
    )
    return [TaskRead.model_validate(t, from_attributes=True) for t in tasks]


@router.get(
    "/tasks/{task_id}",
    response_model=TaskRead,
    summary="Задача по ID",
)
async def get_task(
    task_id: UUID,
    repo: TaskRepoDep,
) -> TaskRead:
    task = await repo.get_by_id(task_id)
    if task is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )
    return TaskRead.model_validate(task, from_attributes=True)


@router.patch(
    "/tasks/{task_id}",
    response_model=TaskRead,
    summary="Обновить задачу (inline)",
)
async def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    repo: TaskRepoDep,
) -> TaskRead:
    task = await repo.get_by_id(task_id)
    if task is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(task, field, value)

    saved = await repo.save(task)
    return TaskRead.model_validate(saved, from_attributes=True)


def _roles_response(view: TaskRolesView) -> TaskRolesRead:
    """Собрать ответ ролей: R — assignee задачи, A/C/I — строки ролей."""
    return TaskRolesRead(
        task_id=view.task.id,
        project_id=view.task.project_id,
        responsible_id=view.task.assignee_id,
        assignments=[
            RaciAssignmentRead.model_validate(item, from_attributes=True)
            for item in view.assignments
        ],
        suggestions=[
            RaciProposalRead(
                role=item.role,
                user_id=item.user_id,
                section_code=item.section_code,
                reason=item.reason,
            )
            for item in view.suggestions
        ],
    )


@router.get(
    "/tasks/{task_id}/roles",
    response_model=TaskRolesRead,
    summary="RACI-роли задачи (A/C/I) и автопредложение",
)
async def get_task_roles(
    task_id: UUID,
    service: RaciServiceDep,
) -> TaskRolesRead:
    """Роли задачи и автопредложение по разделам ПП № 87.

    Предложение не сохранено: его утверждает ГИП через PUT. R (responsible) —
    существующий `assignee` задачи (решение владельца Д1), в таблицу ролей не
    пишется. 404 — задачи нет (или она в чужом проекте: решает гвард изоляции).
    """
    try:
        view = await service.get_task_roles(task_id)
    except RaciTaskNotFoundError as err:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        ) from err
    return _roles_response(view)


@router.put(
    "/tasks/{task_id}/roles",
    response_model=TaskRolesRead,
    summary="Утвердить набор RACI-ролей задачи",
)
async def replace_task_roles(
    task_id: UUID,
    payload: TaskRolesReplace,
    service: RaciServiceDep,
) -> TaskRolesRead:
    """Заменить набор ролей задачи целиком (утверждение ГИПа).

    422 — нарушен инвариант: не ровно один `accountable`, у роли не один
    субъект (`user_id` xor `section_code`), дубль роли, неизвестный
    пользователь или код раздела проекта.
    """
    specs = [
        RaciRoleSpec(
            role=item.role,
            user_id=item.user_id,
            section_code=item.section_code,
        )
        for item in payload.assignments
    ]
    try:
        view = await service.replace_task_roles(task_id, specs)
    except RaciTaskNotFoundError as err:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        ) from err
    except RaciInvariantError as err:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(err),
        ) from err
    return _roles_response(view)


@router.get(
    "/cross-tasks/{cross_task_id}/tasks",
    response_model=list[CrossTaskTaskRead],
    summary="Задачи конкретной пары разделов (ячейки матрицы)",
)
async def list_cross_task_tasks(
    cross_task_id: UUID,
    cross_task_repo: CrossTaskRepoDep,
    task_repo: TaskRepoDep,
) -> list[CrossTaskTaskRead]:
    """Все задачи пары (from_section → to_section) с вычисленной просрочкой."""
    # 1. Найти cross_task
    cross_task = await cross_task_repo.get_by_id(cross_task_id)
    if cross_task is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"CrossTask {cross_task_id} not found",
        )

    # 2. Найти задачи пары
    tasks = await task_repo.get_by_pair(
        cross_task.project_id,
        cross_task.from_section_code,
        cross_task.to_section_code,
    )

    # 3. Обогатить overdue_days
    today = date.today()
    result: list[CrossTaskTaskRead] = []
    for t in tasks:
        overdue_days = 0
        days_until = None
        if t.deadline:
            delta = (today - t.deadline).days
            if t.status not in (TaskStatus.DONE, TaskStatus.CANCELLED):
                overdue_days = max(0, delta)
            days_until = -delta  # отрицательно если просрочено
        result.append(
            CrossTaskTaskRead(
                id=t.id,
                project_id=t.project_id,
                title=t.title,
                description=t.description,
                status=t.status,
                status_raw=t.status_raw,
                assignee_id=t.assignee_id,
                deadline=t.deadline,
                priority=t.priority,
                section_code=t.section_code,
                to_section_code=t.to_section_code,
                sort_order=t.sort_order,
                source=t.source,
                is_complex=t.is_complex,
                created_at=t.created_at,
                updated_at=t.updated_at,
                overdue_days=overdue_days,
                days_until_deadline=days_until,
            )
        )
    return result
