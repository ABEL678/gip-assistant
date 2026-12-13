"""Роут плана-графика («Ось времени»).

GET /api/projects/{id}/timeline — плоский список строк графика: задача, даты
начала/окончания, статус, признак просрочки. Фильтры: проект (в пути) и
диапазон дат (`date_from`/`date_to`), плюс жёсткий предел `limit`, чтобы один
ответ не тянул весь проект целиком.

Порядок операций важен: окно дат фильтруется в SQL **до** `limit`, поэтому
задача окна не отсекается пределом выборки (MAJOR-1 аудита 15.12.2026);
признак `truncated` говорит, что строк в окне больше, чем помещается в ответ.

Критический путь в модели не считается: у `Task` нет связей
«предшественник → последователь». Ответ говорит это явно
(`critical_path.available=false` + `reason`), а не выдаёт подсветку по
догадке.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import TaskRepoDep
from backend.src.application.dto.timeline import (
    CriticalPathRead,
    TimelineRead,
    TimelineRowRead,
)
from backend.src.domain.services.timeline_service import build_timeline
from backend.src.domain.value_objects.timeline_window import timeline_today

router = APIRouter(
    prefix="/api",
    tags=["timeline"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)

#: Предел строк на ответ: график читается порциями, а не «весь проект».
MAX_TIMELINE_ROWS = 2000


@router.get(
    "/projects/{project_id}/timeline",
    response_model=TimelineRead,
    summary="Строки плана-графика проекта (ось времени)",
)
async def get_timeline(
    project_id: UUID,
    repo: TaskRepoDep,
    date_from: date | None = Query(
        default=None,
        description="Начало окна графика (включительно), ISO-дата",
    ),
    date_to: date | None = Query(
        default=None,
        description="Конец окна графика (включительно), ISO-дата",
    ),
    limit: int = Query(
        default=500,
        ge=1,
        le=MAX_TIMELINE_ROWS,
        description=(
            "Предел числа задач в выборке; применяется после фильтра по окну"
        ),
    ),
) -> TimelineRead:
    """Плоские строки графика; пустой проект — пустой список, не ошибка.

    Просрочка считается на дату запроса: срок истёк, задача не `DONE` и не
    `CANCELLED`. Строка с нераспознанным статусом приходит с `status=null` и
    кодом в `status_raw` (терпимое чтение, решение M-3) и просроченной
    считается — закрытой её назвать нельзя.

    Окно дат фильтруется в SQL **до** `limit` (MAJOR-1 аудита 15.12.2026):
    задача, попавшая в окно, не теряется из-за порядка в БД. Если строк в
    окне больше, чем помещается в `limit`, ответ помечен `truncated=true` —
    страница подписывает усечение и не выдаёт его за «задач нет».
    """
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from не может быть позже date_to",
        )

    # Одна лишняя строка: позволяет отличить полную выдачу от усечённой.
    tasks = await repo.get_by_project(
        project_id,
        limit=limit + 1,
        date_from=date_from,
        date_to=date_to,
    )
    plan = build_timeline(
        tasks,
        today=timeline_today(),
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return TimelineRead(
        project_id=project_id,
        range_start=plan.range_start,
        range_end=plan.range_end,
        rows=[
            TimelineRowRead(
                task_id=bar.task_id,
                title=bar.title,
                status=bar.status,
                status_raw=bar.status_raw,
                start_date=bar.start_date,
                end_date=bar.end_date,
                is_overdue=bar.is_overdue,
                overdue_days=bar.overdue_days,
                on_critical_path=bar.on_critical_path,
                section_code=bar.section_code,
                to_section_code=bar.to_section_code,
            )
            for bar in plan.rows
        ],
        critical_path=CriticalPathRead(
            available=plan.critical_path.available,
            reason=plan.critical_path.reason,
            task_ids=list(plan.critical_path.task_ids),
        ),
        truncated=plan.truncated,
    )
