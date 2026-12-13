"""Окно плана-графика в SQL-репозитории и зона дней (MAJOR-1, MINOR-4).

Интеграционный тест (реальная БД, savepoint-изоляция) доказывает главное:
`date_from`/`date_to` фильтруют **до** `limit`, поэтому задача окна не
теряется, даже если в порядке `sort_order, created_at` она стоит после
предела выборки. Второй тест — чистый домен: день начала полосы считается в
зоне плана-графика, а не в UTC, поэтому левый край не уезжает на день.
"""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.task import Task
from backend.src.domain.services.timeline_service import build_timeline
from backend.src.domain.value_objects.enums import TaskStatus


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed(session):
    """Проект с двумя задачами: «Вне окна» (раньше) и «В окне» (позже).

    Returns:
        (project_id, early_id, window_id)
    """
    project_id = uuid4()
    session.add(
        Project(
            id=project_id,
            name="Test Timeline Window",
            code=f"WIN-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    await session.flush()

    early_id = uuid4()
    session.add(
        TaskModel(
            id=early_id,
            project_id=project_id,
            title="Вне окна",
            status="NOT_STARTED",
            sort_order=1,
            source="manual",
            deadline=date(2999, 1, 20),
            created_at=datetime(2998, 1, 1, 9, 0, tzinfo=UTC),
        )
    )
    window_id = uuid4()
    session.add(
        TaskModel(
            id=window_id,
            project_id=project_id,
            title="В окне",
            status="NOT_STARTED",
            sort_order=2,
            source="manual",
            deadline=date(2999, 3, 10),
            created_at=datetime(2999, 2, 1, 9, 0, tzinfo=UTC),
        )
    )
    await session.flush()
    return project_id, early_id, window_id


@pytest.mark.asyncio(loop_scope="function")
async def test_window_filter_is_applied_before_limit(session):
    """MAJOR-1: фильтр окна в SQL — до `limit`, задача окна не теряется."""
    project_id, early_id, window_id = await _seed(session)
    repo = SqlAlchemyTaskRepository(session)

    # Без окна усечение до одной строки отдаёт первую по sort_order.
    first = await repo.get_by_project(project_id, limit=1)
    assert [task.id for task in first] == [early_id]

    # С окном предел применяется к отфильтрованному набору: задача окна цела.
    filtered = await repo.get_by_project(
        project_id,
        limit=1,
        date_from=date(2999, 2, 1),
        date_to=date(2999, 3, 31),
    )
    assert [task.id for task in filtered] == [window_id]

    # Предел, который больше числа строк окна, отдаёт всё, что есть в окне.
    probe = await repo.get_by_project(
        project_id,
        limit=2,
        date_from=date(2999, 2, 1),
        date_to=date(2999, 3, 31),
    )
    assert [task.id for task in probe] == [window_id]


def test_start_date_uses_timeline_zone_day():
    """MINOR-4: день полосы — по зоне плана-графика, без сдвига на день.

    22:30 UTC 10.02 — это 01:30 МСК 11.02: человек видит 11-е число, и
    `start_date` тоже 11-е (в UTC-базе было бы 10-е).
    """
    stamp = datetime(2999, 2, 10, 22, 30, tzinfo=UTC)
    task = Task(
        project_id=uuid4(),
        title="Ночная задача",
        status=TaskStatus.IN_PROGRESS,
        deadline=date(2999, 3, 1),
        created_at=stamp,
        updated_at=stamp,
    )

    plan = build_timeline([task], today=date(2999, 2, 12))

    assert plan.rows[0].start_date == date(2999, 2, 11)
