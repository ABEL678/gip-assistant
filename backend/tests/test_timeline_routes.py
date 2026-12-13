"""Роут-тесты плана-графика (`GET /api/projects/{id}/timeline`).

Приложение поднимается по правилу проекта: `httpx.AsyncClient` +
`ASGITransport`, роутер подключается в собственное приложение, зависимости
подменяются точечно. Гвард изоляции — **живой**: подменяется только то, что
он читает (проект, членство, сессия, актор), поэтому кейс «чужой проект»
доказывает политику доступа, а не заглушку.

Проверяется форма ответа для четырёх состояний: пустой проект, задачи без
просрочек, задачи с просрочкой, критический путь (недоступен с причиной).
"""

from datetime import UTC, date, datetime, time
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user, get_task_repo
from backend.src.adapters.api.routes.timeline import router as timeline_router
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import TaskStatus, UserRole
from backend.src.domain.value_objects.timeline_window import local_day
from backend.tests.auth_test_utils import (
    PERMISSIVE_MEMBERSHIP,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)


def _task(
    *,
    project_id,
    title: str,
    deadline: date | None,
    created: date,
    status: TaskStatus | None = TaskStatus.IN_PROGRESS,
    status_raw: str | None = None,
) -> Task:
    stamp = datetime.combine(created, time(9, 0), tzinfo=UTC)
    return Task(
        project_id=project_id,
        title=title,
        status=status,
        status_raw=status_raw,
        deadline=deadline,
        created_at=stamp,
        updated_at=stamp,
        section_code="АР",
        to_section_code="КР",
    )


class _TaskRepoStub:
    """Репозиторий задач: окно и `limit` применяет как SQL-репозиторий.

    Порядок важен: сначала отбираются задачи окна, и только потом список
    усекается `limit`. Обратный порядок повторил бы дефект MAJOR-1 (задача
    окна теряется из-за предела выборки) вместо того, чтобы его ловить.
    """

    def __init__(self, tasks: list[Task] | None = None) -> None:
        self.tasks = tasks or []
        self.calls: list[dict[str, object]] = []

    async def get_by_project(
        self,
        project_id,
        limit=500,
        offset=0,
        status=None,
        date_from=None,
        date_to=None,
    ):
        self.calls.append(
            {
                "project_id": project_id,
                "limit": limit,
                "date_from": date_from,
                "date_to": date_to,
            }
        )
        in_window = [
            task for task in self.tasks if _in_window(task, date_from, date_to)
        ]
        return in_window[:limit]


def _in_window(
    task: Task, date_from: date | None, date_to: date | None
) -> bool:
    """То же окно, что и в SQL-репозитории: пересечение полосы с окном."""
    start = local_day(task.created_at)
    finish = task.deadline or start
    if date_from is not None and finish < date_from:
        return False
    return not (date_to is not None and start > date_to)


def _app(
    repo: _TaskRepoStub,
    *,
    member_scope=PERMISSIVE_MEMBERSHIP,
    role: UserRole = UserRole.ADMIN,
) -> FastAPI:
    app = FastAPI()
    app.include_router(timeline_router)
    app.dependency_overrides[get_current_user] = lambda: make_actor(role)
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: member_repo_stub(
        member_scope
    )
    app.dependency_overrides[get_task_repo] = lambda: repo
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


async def _get(app: FastAPI, path: str) -> httpx.Response:
    async with _client(app) as client:
        return await client.get(path)


@pytest.mark.asyncio
async def test_empty_project_returns_empty_rows_not_error():
    project_id = uuid4()
    response = await _get(_app(_TaskRepoStub()), f"/api/projects/{project_id}/timeline")

    assert response.status_code == 200
    body = response.json()
    assert body["project_id"] == str(project_id)
    assert body["rows"] == []
    assert body["range_start"] is None
    assert body["range_end"] is None
    assert body["critical_path"]["available"] is False
    assert body["critical_path"]["reason"]


@pytest.mark.asyncio
async def test_rows_without_overdue_have_clean_flags():
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="Сдать том 7",
                deadline=date(2999, 6, 1),
                created=date(2999, 1, 10),
            ),
            _task(
                project_id=project_id,
                title="Согласовать планировку",
                deadline=date(2999, 7, 15),
                created=date(2999, 2, 1),
                status=TaskStatus.REVIEW,
            ),
        ]
    )
    response = await _get(_app(repo), f"/api/projects/{project_id}/timeline")

    assert response.status_code == 200
    rows = response.json()["rows"]
    assert [row["title"] for row in rows] == ["Сдать том 7", "Согласовать планировку"]
    assert all(row["is_overdue"] is False for row in rows)
    assert all(row["overdue_days"] == 0 for row in rows)
    assert rows[1]["status"] == "REVIEW"
    assert rows[0]["start_date"] == "2999-01-10"


@pytest.mark.asyncio
async def test_overdue_task_is_flagged_and_closed_task_is_not():
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="Просроченная",
                deadline=date(2000, 1, 10),
                created=date(1999, 12, 1),
            ),
            _task(
                project_id=project_id,
                title="Закрытая",
                deadline=date(2000, 1, 10),
                created=date(1999, 12, 1),
                status=TaskStatus.DONE,
            ),
        ]
    )
    response = await _get(_app(repo), f"/api/projects/{project_id}/timeline")

    assert response.status_code == 200
    rows = {row["title"]: row for row in response.json()["rows"]}
    assert rows["Просроченная"]["is_overdue"] is True
    assert rows["Просроченная"]["overdue_days"] > 0
    assert rows["Закрытая"]["is_overdue"] is False


@pytest.mark.asyncio
async def test_critical_path_is_explicitly_unavailable():
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="А",
                deadline=date(2999, 5, 1),
                created=date(2999, 1, 1),
            )
        ]
    )
    response = await _get(_app(repo), f"/api/projects/{project_id}/timeline")

    body = response.json()
    assert body["critical_path"]["available"] is False
    assert "зависимост" in body["critical_path"]["reason"]
    assert body["critical_path"]["task_ids"] == []
    assert all(row["on_critical_path"] is False for row in body["rows"])


@pytest.mark.asyncio
async def test_date_window_filters_rows_on_server_side():
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="Раньше окна",
                deadline=date(2999, 1, 20),
                created=date(2999, 1, 1),
            ),
            _task(
                project_id=project_id,
                title="В окне",
                deadline=date(2999, 3, 10),
                created=date(2999, 2, 1),
            ),
        ]
    )
    response = await _get(
        _app(repo),
        f"/api/projects/{project_id}/timeline"
        "?date_from=2999-02-01&date_to=2999-03-31",
    )

    assert response.status_code == 200
    assert [row["title"] for row in response.json()["rows"]] == ["В окне"]
    # Окно уходит в репозиторий: фильтр применяется там же, где `limit`.
    assert repo.calls[0]["date_from"] == date(2999, 2, 1)
    assert repo.calls[0]["date_to"] == date(2999, 3, 31)


@pytest.mark.asyncio
async def test_inverted_window_is_rejected():
    project_id = uuid4()
    response = await _get(
        _app(_TaskRepoStub()),
        f"/api/projects/{project_id}/timeline"
        "?date_from=2999-05-01&date_to=2999-01-01",
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_limit_is_passed_to_repository():
    """В репозиторий уходит `limit + 1` — чтобы отличить усечение."""
    project_id = uuid4()
    repo = _TaskRepoStub()
    response = await _get(_app(repo), f"/api/projects/{project_id}/timeline?limit=25")

    assert response.status_code == 200
    assert repo.calls[0]["project_id"] == project_id
    assert repo.calls[0]["limit"] == 26
    assert response.json()["truncated"] is False


@pytest.mark.asyncio
async def test_task_in_window_is_not_lost_to_limit():
    """MAJOR-1: задача окна не теряется из-за предела выборки.

    Порядок в репозитории — `sort_order, created_at`: задача окна стоит
    второй, поэтому при усечении до фильтра окна ответ был бы `200 []` и
    страница показала бы ложное «в окне задач нет».
    """
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="Вне окна",
                deadline=date(2999, 1, 20),
                created=date(2998, 1, 1),
            ),
            _task(
                project_id=project_id,
                title="В окне",
                deadline=date(2999, 3, 10),
                created=date(2999, 2, 1),
            ),
        ]
    )
    response = await _get(
        _app(repo),
        f"/api/projects/{project_id}/timeline"
        "?date_from=2999-02-01&date_to=2999-03-31&limit=1",
    )

    assert response.status_code == 200
    body = response.json()
    assert [row["title"] for row in body["rows"]] == ["В окне"]
    assert body["truncated"] is False


@pytest.mark.asyncio
async def test_truncated_flag_marks_partial_response():
    """Строк в окне больше, чем помещается в `limit` — ответ это говорит."""
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title=f"В окне {index}",
                deadline=date(2999, 3, 10),
                created=date(2999, 2, index),
            )
            for index in (1, 2, 3)
        ]
    )
    response = await _get(
        _app(repo),
        f"/api/projects/{project_id}/timeline"
        "?date_from=2999-02-01&date_to=2999-03-31&limit=2",
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body["rows"]) == 2
    assert body["truncated"] is True


@pytest.mark.asyncio
async def test_foreign_project_is_not_found():
    """Живой гвард: членства в проекте нет — 404, тела строк нет."""
    project_id = uuid4()
    repo = _TaskRepoStub(
        [
            _task(
                project_id=project_id,
                title="Чужая задача",
                deadline=date(2999, 5, 1),
                created=date(2999, 1, 1),
            )
        ]
    )
    app = _app(repo, member_scope=uuid4(), role=UserRole.GIP)
    response = await _get(app, f"/api/projects/{project_id}/timeline")

    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL
    assert repo.calls == []
