"""Тесты расчёта плана-графика (`timeline_service`).

Кейсы — ровно те, что просит задача «Ось времени»:

* данные без просрочек — ни одна строка не помечена просроченной;
* данные с просрочкой — помечена именно просроченная строка, закрытая задача
  (DONE/CANCELLED) просроченной не считается;
* критический путь — недоступен с **явной** причиной (зависимостей в модели
  нет), ни одна строка тихо не подсвечивается;
* пустой проект — пустые строки и `None` в границах шкалы, без исключений.
"""

from datetime import UTC, date, datetime, time
from uuid import uuid4

from backend.src.domain.entities.task import Task
from backend.src.domain.services.timeline_service import (
    CRITICAL_PATH_UNAVAILABLE_REASON,
    build_timeline,
)
from backend.src.domain.value_objects.enums import TaskStatus

TODAY = date(2026, 3, 1)


def _task(
    *,
    title: str = "Задача",
    deadline: date | None = None,
    created: date | None = None,
    status: TaskStatus | None = TaskStatus.IN_PROGRESS,
    status_raw: str | None = None,
    section_code: str | None = "АР",
    to_section_code: str | None = "КР",
) -> Task:
    """Задача с фиксированными датами (часы не участвуют в расчёте)."""
    created_date = created or date(2026, 1, 10)
    return Task(
        project_id=uuid4(),
        title=title,
        status=status,
        status_raw=status_raw,
        deadline=deadline,
        created_at=datetime.combine(created_date, time(12, 0), tzinfo=UTC),
        updated_at=datetime.combine(created_date, time(12, 0), tzinfo=UTC),
        section_code=section_code,
        to_section_code=to_section_code,
    )


def test_empty_project_gives_empty_rows_and_no_range():
    plan = build_timeline([], today=TODAY)

    assert plan.rows == ()
    assert plan.range_start is None
    assert plan.range_end is None
    assert plan.critical_path.available is False
    assert plan.critical_path.reason == CRITICAL_PATH_UNAVAILABLE_REASON


def test_no_overdue_rows_when_all_deadlines_in_future():
    plan = build_timeline(
        [
            _task(title="А", deadline=date(2026, 3, 5)),
            _task(title="Б", deadline=date(2026, 4, 1)),
        ],
        today=TODAY,
    )

    assert [bar.is_overdue for bar in plan.rows] == [False, False]
    assert [bar.overdue_days for bar in plan.rows] == [0, 0]


def test_overdue_row_is_red_and_closed_row_is_not():
    plan = build_timeline(
        [
            _task(title="Просрочена", deadline=date(2026, 2, 20)),
            _task(title="Закрыта", deadline=date(2026, 2, 20), status=TaskStatus.DONE),
            _task(
                title="Отменена",
                deadline=date(2026, 2, 20),
                status=TaskStatus.CANCELLED,
            ),
        ],
        today=TODAY,
    )

    by_title = {bar.title: bar for bar in plan.rows}
    assert by_title["Просрочена"].is_overdue is True
    assert by_title["Просрочена"].overdue_days == 9  # 20.02 → 01.03
    assert by_title["Закрыта"].is_overdue is False
    assert by_title["Отменена"].is_overdue is False


def test_unrecognized_status_is_treated_as_open():
    """Строка с нераспознанным статусом (`status=None`) закрытой не считается."""
    plan = build_timeline(
        [
            _task(
                title="Битая строка",
                deadline=date(2026, 2, 25),
                status=None,
                status_raw="СДЕЛАНО?",
            )
        ],
        today=TODAY,
    )

    bar = plan.rows[0]
    assert bar.status is None
    assert bar.status_raw == "СДЕЛАНО?"
    assert bar.is_overdue is True


def test_critical_path_unavailable_and_no_row_is_bold():
    plan = build_timeline(
        [
            _task(title="А", deadline=date(2026, 3, 5), created=date(2026, 1, 10)),
            _task(title="Б", deadline=date(2026, 3, 20), created=date(2026, 1, 12)),
        ],
        today=TODAY,
    )

    assert plan.critical_path.available is False
    assert plan.critical_path.reason is not None
    assert "зависимост" in plan.critical_path.reason
    assert plan.critical_path.task_ids == ()
    assert all(bar.on_critical_path is False for bar in plan.rows)


def test_start_date_is_task_creation_date_and_range_follows_data():
    plan = build_timeline(
        [
            _task(title="А", deadline=date(2026, 3, 10), created=date(2026, 2, 1)),
            _task(title="Б", deadline=None, created=date(2026, 2, 3)),
        ],
        today=TODAY,
    )

    assert [bar.start_date for bar in plan.rows] == [
        date(2026, 2, 1),
        date(2026, 2, 3),
    ]
    assert plan.range_start == date(2026, 2, 1)
    assert plan.range_end == date(2026, 3, 10)


def test_window_filters_out_rows_outside_dates():
    plan = build_timeline(
        [
            _task(title="Раньше окна", deadline=date(2026, 1, 20), created=date(2026, 1, 1)),
            _task(title="В окне", deadline=date(2026, 3, 10), created=date(2026, 2, 1)),
            _task(title="Позже окна", deadline=date(2026, 6, 1), created=date(2026, 5, 1)),
        ],
        today=TODAY,
        date_from=date(2026, 2, 1),
        date_to=date(2026, 3, 31),
    )

    assert [bar.title for bar in plan.rows] == ["В окне"]


def test_window_keeps_task_started_before_window_but_unfinished():
    plan = build_timeline(
        [_task(title="Длинная", deadline=date(2026, 4, 1), created=date(2025, 12, 1))],
        today=TODAY,
        date_from=date(2026, 2, 1),
        date_to=date(2026, 2, 28),
    )

    assert [bar.title for bar in plan.rows] == ["Длинная"]


def test_task_without_deadline_and_without_window_is_shown_as_point():
    plan = build_timeline(
        [_task(title="Без срока", deadline=None, created=date(2026, 2, 10))],
        today=TODAY,
    )

    bar = plan.rows[0]
    assert bar.end_date is None
    assert bar.is_overdue is False
    assert plan.range_end == date(2026, 2, 10)
