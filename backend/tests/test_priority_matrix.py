"""Тесты read-only проекции Эйзенхауэра (шаг 1.4 плана методик).

Проверяются правила важности/срочности (`PriorityMatrixService.build`),
порог рабочих дней и маршрут `GET /api/projects/{id}/priority-matrix`
(httpx.AsyncClient + ASGITransport, как требует AGENTS.md).

Роут-кейсы идут через **живой** гвард: `enforce_ownership` и
`require_permission` не глушатся, подменяются только актор
(`get_current_user`), сессия и репозитории, которые читает гвард (образец —
`backend/tests/test_rfis_isolation.py`), плюс сервис проекции.
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.api.routes.matrix import router as matrix_router
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.priority_matrix_service import (
    PRIORITY_MATRIX_URGENT_WORKING_DAYS,
    PriorityMatrixService,
    working_days_until,
)
from backend.src.domain.value_objects.enums import (
    PriorityQuadrant,
    ProjectMemberRole,
    RfiState,
    TaskStatus,
    UserRole,
)

PROJECT_ID = uuid4()
#: Четверг — удобная точка отсчёта: пятница и понедельник рабочие.
TODAY = date(2026, 12, 17)


class FakeTaskRepo:
    def __init__(self, tasks: list[Task]) -> None:
        self._tasks = tasks

    async def get_by_project(self, project_id, **kwargs):
        return list(self._tasks)


class FakeDecisionRepo:
    def __init__(self, decisions: dict) -> None:
        self._decisions = decisions

    async def get_by_id(self, decision_id):
        return self._decisions.get(decision_id)


class FakeGoalRepo:
    def __init__(self, goals: dict) -> None:
        self._goals = goals

    async def get_by_id(self, goal_id):
        return self._goals.get(goal_id)


def _service(tasks, *, decisions=None, goals=None) -> PriorityMatrixService:
    return PriorityMatrixService(
        task_repo=FakeTaskRepo(tasks),
        decision_repo=FakeDecisionRepo(decisions or {}),
        goal_repo=FakeGoalRepo(goals or {}),
    )


def _task(**kwargs) -> Task:
    base = {"project_id": PROJECT_ID, "title": "Задача"}
    base.update(kwargs)
    return Task(**base)


async def _empty_session():
    """Сессия БД не нужна: гвард и сервис работают на подменённых репозиториях."""
    yield None


def _project(project_id) -> Project:
    now = datetime.now(UTC)
    return Project(
        id=project_id,
        name="Проект",
        code="P-1",
        owner_user_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def _guarded_app(service, *, actor: User, member: bool = True) -> FastAPI:
    """Приложение с живым гвардом; подменяются актор и читаемые им репозитории."""
    project = _project(PROJECT_ID)
    membership = (
        ProjectMember(
            project_id=PROJECT_ID,
            user_id=actor.id,
            role_in_project=ProjectMemberRole.GIP,
        )
        if member
        else None
    )
    app = FastAPI()
    app.include_router(matrix_router)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_priority_matrix_service] = lambda: service
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    return app


def test_working_days_skips_weekend():
    """Пятница и понедельник считаются, суббота/воскресенье — нет."""
    assert working_days_until(TODAY, date(2026, 12, 18)) == 1
    assert working_days_until(TODAY, date(2026, 12, 21)) == 2
    assert working_days_until(TODAY, date(2026, 12, 15)) == 0
    assert working_days_until(TODAY, TODAY) == 0


@pytest.mark.asyncio
async def test_quadrants_by_priority_and_deadline():
    """Важно и срочно / не важно и не срочно / просроченная неважная."""
    do_now = _task(
        title="Важная и срочная", priority=1, deadline=date(2026, 12, 18)
    )
    later = _task(title="Ни то ни другое", priority=4)
    overdue = _task(
        title="Просрочена",
        priority=4,
        deadline=date(2026, 12, 15),
        status=TaskStatus.IN_PROGRESS,
    )
    entries = await _service([do_now, later, overdue]).build(PROJECT_ID, today=TODAY)
    by_id = {entry.task_id: entry for entry in entries}

    assert by_id[do_now.id].quadrant == PriorityQuadrant.DO_NOW
    assert any("приоритет задачи 1" in r for r in by_id[do_now.id].reasons)
    assert any("осталось 1 раб. дн." in r for r in by_id[do_now.id].reasons)

    assert by_id[later.id].quadrant == PriorityQuadrant.LATER
    assert by_id[later.id].reasons == []

    assert by_id[overdue.id].quadrant == PriorityQuadrant.DELEGATE
    assert any("просрочено" in r for r in by_id[overdue.id].reasons)
    # Сортировка: сначала «делать сейчас».
    assert entries[0].quadrant == PriorityQuadrant.DO_NOW


@pytest.mark.asyncio
async def test_importance_from_high_priority_goal():
    """Связь с целью высокого приоритета через решение делает задачу важной."""
    goal = Goal(project_id=PROJECT_ID, formulation="Сдать проект", priority=1)
    decision = Decision(
        project_id=PROJECT_ID, formulation="Решение", goal_ids=[goal.id]
    )
    task = _task(title="Из решения", decision_id=decision.id)
    entries = await _service(
        [task], decisions={decision.id: decision}, goals={goal.id: goal}
    ).build(PROJECT_ID, today=TODAY)

    assert entries[0].importance is True
    assert entries[0].urgency is False
    assert entries[0].quadrant == PriorityQuadrant.SCHEDULE
    assert any("связь с целью" in r for r in entries[0].reasons)


@pytest.mark.asyncio
async def test_blocking_rfi_makes_task_urgent():
    """Открытый RFI блокирует работу — срочность без срока задачи."""
    rfi = _task(title="RFI", is_rfi=True, rfi_state=RfiState.OPEN)
    answered = _task(title="Отвеченный RFI", is_rfi=True, rfi_state=RfiState.ANSWERED)
    entries = await _service([rfi, answered]).build(PROJECT_ID, today=TODAY)
    by_id = {entry.task_id: entry for entry in entries}

    assert by_id[rfi.id].urgency is True
    assert any("блокирующий RFI" in r for r in by_id[rfi.id].reasons)
    assert by_id[answered.id].urgency is False


@pytest.mark.asyncio
async def test_closed_tasks_excluded_from_projection():
    """Закрытые задачи в проекцию не входят — даже с priority=1 и открытым RFI."""
    done = _task(
        title="Готово",
        priority=1,
        deadline=date(2026, 12, 1),
        status=TaskStatus.DONE,
    )
    cancelled = _task(title="Отменено", priority=1, status=TaskStatus.CANCELLED)
    done_rfi = _task(
        title="Готово с RFI",
        priority=1,
        is_rfi=True,
        rfi_state=RfiState.OPEN,
        status=TaskStatus.DONE,
    )
    entries = await _service([done, cancelled, done_rfi]).build(
        PROJECT_ID, today=TODAY
    )

    assert entries == []


@pytest.mark.asyncio
async def test_active_priority_one_task_stays_do_now():
    """Активная задача с priority=1 и близким сроком по-прежнему «делать сейчас»."""
    active = _task(
        title="В работе",
        priority=1,
        deadline=date(2026, 12, 18),
        status=TaskStatus.IN_PROGRESS,
    )
    entries = await _service([active]).build(PROJECT_ID, today=TODAY)
    by_id = {entry.task_id: entry for entry in entries}

    assert set(by_id) == {active.id}
    assert by_id[active.id].quadrant == PriorityQuadrant.DO_NOW


@pytest.mark.asyncio
async def test_route_returns_projection_with_threshold():
    """GET /api/projects/{id}/priority-matrix — 200 и порог рабочих дней."""
    task = _task(title="Срочная", priority=2, deadline=date(2026, 12, 18))
    app = _guarded_app(
        _service([task]), actor=User(name="gip", role=UserRole.GIP)
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/projects/{PROJECT_ID}/priority-matrix")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == str(PROJECT_ID)
    assert body["urgent_working_days"] == PRIORITY_MATRIX_URGENT_WORKING_DAYS
    assert len(body["entries"]) == 1
    entry = body["entries"][0]
    assert entry["task_id"] == str(task.id)
    assert entry["importance"] is True
    assert set(entry) >= {"importance", "urgency", "quadrant", "reasons"}


@pytest.mark.asyncio
async def test_route_hides_foreign_project_404():
    """Проект без членства актора — 404 с общим телом (fail-closed)."""
    task = _task(title="Чужая", priority=1, deadline=date(2026, 12, 18))
    app = _guarded_app(
        _service([task]),
        actor=User(name="gip", role=UserRole.GIP),
        member=False,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/projects/{PROJECT_ID}/priority-matrix")

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL
