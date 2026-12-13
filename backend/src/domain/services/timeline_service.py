"""Расчёт строк плана-графика («Ось времени»).

Источник данных — только `Task`: срок (`deadline`), дата создания
(`created_at`), статус и пара разделов. Что в модели **есть** и чего в ней
**нет** — важнее самого расчёта, потому что от этого зависит честность UI:

* плановой даты начала у задачи нет — начало полосы берётся как дата создания
  задачи (`created_at`); это допущение, и оно подписано в UI;
* связей «предшественник → последователь» у задачи нет — критический путь
  **не рассчитывается**: `CriticalPath.available = False` и явная причина,
  вместо подсветки по догадке.

Модуль чистый: ни FastAPI, ни SQLAlchemy, ни Pydantic. Даты и «сегодня»
передаются аргументами — расчёт воспроизводим в тестах без часов.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import TaskStatus
from backend.src.domain.value_objects.timeline_window import local_day

#: Статусы, при которых истёкший срок просрочкой не считается: задача закрыта.
CLOSED_STATUSES: frozenset[TaskStatus] = frozenset(
    {TaskStatus.DONE, TaskStatus.CANCELLED}
)

#: Причина недоступности критического пути. Одна на модель, а не на проект:
#: отсутствие зависимостей — свойство `Task`, а не конкретной выборки.
CRITICAL_PATH_UNAVAILABLE_REASON = (
    "В модели задачи нет связей «предшественник → последователь»: у Task нет "
    "поля зависимостей и таблицы связей. Критический путь не рассчитывается — "
    "подсветка по догадке не рисуется."
)


@dataclass(frozen=True)
class TimelineBar:
    """Полоса задачи на шкале плана-графика.

    Args:
        task_id: Идентификатор задачи.
        title: Заголовок задачи.
        status: Статус; `None` — статус строки не распознан (терпимое чтение).
        status_raw: Фактический код нераспознанного статуса (`None` у здоровой).
        start_date: Начало полосы (дата создания задачи — плановой нет).
        end_date: Срок (`deadline`); `None` — задача без срока.
        is_overdue: Срок истёк, а задача не закрыта.
        overdue_days: На сколько дней просрочено (0 — не просрочено).
        on_critical_path: Задача на критическом пути; всегда `False`, пока в
            модели нет зависимостей.
        section_code: Раздел-источник задания.
        to_section_code: Раздел-получатель задания.
    """

    task_id: UUID
    title: str
    status: TaskStatus | None
    status_raw: str | None
    start_date: date
    end_date: date | None
    is_overdue: bool
    overdue_days: int
    on_critical_path: bool
    section_code: str | None
    to_section_code: str | None


@dataclass(frozen=True)
class CriticalPath:
    """Состояние критического пути для выборки.

    Args:
        available: Можно ли считать критический путь на этих данных.
        reason: Причина недоступности (обязательна при `available=False`).
        task_ids: Задачи критического пути (пусто при `available=False`).
    """

    available: bool
    reason: str | None = None
    task_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class TimelinePlan:
    """Готовый план-график выборки.

    Args:
        rows: Строки графика (пустой проект — пустой кортеж, не ошибка).
        range_start: Начало шкалы по данным (`None` — данных нет).
        range_end: Конец шкалы по данным (`None` — данных нет).
        critical_path: Состояние критического пути.
        truncated: Строк в окне больше, чем помещается в `limit`; шкала и
            границы посчитаны по показанным строкам.
    """

    rows: tuple[TimelineBar, ...]
    range_start: date | None
    range_end: date | None
    critical_path: CriticalPath
    truncated: bool = False


def build_timeline(
    tasks: list[Task],
    *,
    today: date,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int | None = None,
) -> TimelinePlan:
    """Собрать строки плана-графика из задач проекта.

    Фильтр по диапазону дат — пересечение полосы задачи с окном
    `[date_from, date_to]`: задача, начавшаяся раньше окна и не законченная в
    нём, остаётся в выборке. Задача без срока попадает в окно по дате начала.

    Предел `limit` применяется **после** фильтра окна: сначала отбираются
    задачи, попавшие в окно, и только потом список усекается. Усечение видно
    вызывающему (`truncated`), поэтому «в окне задач нет» и «в окне их больше,
    чем помещается» — разные ответы и разные сообщения в UI.

    Args:
        tasks: Задачи проекта (уже ограниченные выборкой репозитория).
        today: Опорная дата для признака просрочки.
        date_from: Начало окна (включительно); `None` — без нижней границы.
        date_to: Конец окна (включительно); `None` — без верхней границы.
        limit: Предел числа строк после фильтра окна; `None` — без предела.

    Returns:
        План-график выборки. Пустой список задач даёт пустые `rows` и `None`
        в границах шкалы — страница показывает пустое состояние, а не падает.
    """
    rows: list[TimelineBar] = []
    for task in tasks:
        start = _start_date(task, today)
        end = task.deadline
        if not _in_window(start, end, date_from, date_to):
            continue
        overdue_days = _overdue_days(task, end, today)
        rows.append(
            TimelineBar(
                task_id=task.id,
                title=task.title,
                status=task.status,
                status_raw=task.status_raw,
                start_date=start,
                end_date=end,
                is_overdue=overdue_days > 0,
                overdue_days=overdue_days,
                # Зависимостей в модели нет — критический путь не рисуется.
                on_critical_path=False,
                section_code=task.section_code,
                to_section_code=task.to_section_code,
            )
        )

    rows.sort(key=lambda bar: (bar.start_date, bar.end_date or bar.start_date))
    truncated = limit is not None and len(rows) > limit
    if truncated and limit is not None:
        rows = rows[:limit]
    return TimelinePlan(
        rows=tuple(rows),
        range_start=min((bar.start_date for bar in rows), default=None),
        range_end=max((bar.end_date or bar.start_date for bar in rows), default=None),
        critical_path=CriticalPath(
            available=False,
            reason=CRITICAL_PATH_UNAVAILABLE_REASON,
        ),
        truncated=truncated,
    )


def _start_date(task: Task, today: date) -> date:
    """Начало полосы: дата создания задачи, иначе срок, иначе `today`.

    Плановой даты начала в модели нет — это осознанное допущение, а не
    «примерная» дата: у импортированной строки `created_at` есть всегда.
    День берётся в зоне плана-графика (`local_day`), а не в UTC: иначе
    задача, созданная в 01:00 по Москве, уезжает на день назад.
    """
    if task.created_at is not None:
        return local_day(task.created_at)
    return task.deadline or today


def _overdue_days(task: Task, end: date | None, today: date) -> int:
    """Дней просрочки: 0, если срока нет или задача закрыта."""
    if end is None or task.status in CLOSED_STATUSES:
        return 0
    return max(0, (today - end).days)


def _in_window(
    start: date,
    end: date | None,
    date_from: date | None,
    date_to: date | None,
) -> bool:
    """Пересекается ли полоса задачи с окном дат."""
    finish = end or start
    if date_from is not None and finish < date_from:
        return False
    return not (date_to is not None and start > date_to)
