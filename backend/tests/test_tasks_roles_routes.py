"""Тесты маршрутов RACI-ролей задачи (шаг 1.2).

FastAPI 0.143 + middleware несовместимы с sync `TestClient`, поэтому —
`httpx.AsyncClient` + `ASGITransport` и отдельное приложение из одного
роутера (`backend/tests/test_premises_routes.py` — образец).

Гварды **живые**: `enforce_ownership` и `require_permission` не глушатся
(реестр долга `test_auth_test_utils_debt.py` пуст, новые заглушки запрещены).
Подменяются только актор (`get_current_user`), сессия и репозитории, которые
читает гвард (образец — `backend/tests/test_rfis_isolation.py`), плюс сервис
ролей. Гвард идёт по ветке `task_id`: задача → её проект → членство актора,
поэтому каждый кейс строится вокруг участника проекта.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.api.routes.tasks import router as tasks_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RaciRole,
    UserRole,
)
from backend.tests.test_raci_service import PROJECT_ID, _service, _task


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


def _actor() -> User:
    """Актор с ролью ГИП: ролевой гейт пропускает и чтение, и запись."""
    return User(name="gip", role=UserRole.GIP)


def _guarded_app(service, *, actor: User, task, member: bool = True) -> FastAPI:
    """Приложение с живым гвардом; подменяются актор и читаемые им репозитории."""
    project_id = task.project_id if task is not None else PROJECT_ID
    project = _project(project_id)
    membership = (
        ProjectMember(
            project_id=project_id,
            user_id=actor.id,
            role_in_project=ProjectMemberRole.GIP,
        )
        if member
        else None
    )
    app = FastAPI()
    app.include_router(tasks_router)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_raci_service] = lambda: service
    # task_repo читает и гвард (ветка task_id), и сервис ролей.
    app.dependency_overrides[deps.get_task_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=task)
    )
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_get_roles_returns_assignee_and_suggestions():
    """GET ролей: R — assignee задачи, A — предложение по разделу-получателю."""
    task = _task(assignee_id=uuid4())
    member = ProjectMember(
        project_id=PROJECT_ID,
        user_id=uuid4(),
        role_in_project=ProjectMemberRole.GROUP_LEAD,
    )
    service, _repo = _service(
        [task], members=[member], member_codes={member.id: ["КР"]}
    )
    app = _guarded_app(service, actor=_actor(), task=task)

    async with _client(app) as client:
        response = await client.get(f"/api/tasks/{task.id}/roles")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["task_id"] == str(task.id)
    assert body["responsible_id"] == str(task.assignee_id)
    assert body["assignments"] == []
    roles = {item["role"] for item in body["suggestions"]}
    assert RaciRole.ACCOUNTABLE.value in roles


@pytest.mark.asyncio
async def test_get_roles_404_for_unknown_task():
    """404 — задачи нет: отвечает живой гвард (fail-closed, общее тело)."""
    service, _repo = _service([])
    app = _guarded_app(service, actor=_actor(), task=None)
    async with _client(app) as client:
        response = await client.get(f"/api/tasks/{uuid4()}/roles")
    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_put_roles_saves_and_returns_assignments():
    """PUT ролей: валидный набор сохранён и возвращён."""
    task = _task()
    user_id = uuid4()
    service, repo = _service([task], users=[user_id])

    payload = {
        "assignments": [
            {"role": "accountable", "user_id": str(user_id)},
            {"role": "consulted", "section_code": "АР"},
        ]
    }
    app = _guarded_app(service, actor=_actor(), task=task)
    async with _client(app) as client:
        response = await client.put(f"/api/tasks/{task.id}/roles", json=payload)

    assert response.status_code == 200, response.text
    body = response.json()
    assert {item["role"] for item in body["assignments"]} == {
        "accountable",
        "consulted",
    }
    assert all(item["object_type"] == "task" for item in body["assignments"])
    assert repo.replace_calls == 1


@pytest.mark.asyncio
async def test_put_roles_422_on_invariant_violation():
    """422 — не ровно один accountable и роль без субъекта."""
    task = _task()
    service, repo = _service([task])

    two_accountable = {
        "assignments": [
            {"role": "accountable", "section_code": "АР"},
            {"role": "accountable", "section_code": "КР"},
        ]
    }
    no_accountable = {"assignments": [{"role": "informed", "section_code": "АР"}]}
    app = _guarded_app(service, actor=_actor(), task=task)
    async with _client(app) as client:
        first = await client.put(f"/api/tasks/{task.id}/roles", json=two_accountable)
        second = await client.put(f"/api/tasks/{task.id}/roles", json=no_accountable)

    assert first.status_code == 422, first.text
    assert "accountable" in first.json()["detail"]
    assert second.status_code == 422, second.text
    assert repo.replace_calls == 0


@pytest.mark.asyncio
async def test_put_roles_empty_set_clears_all_roles():
    """PUT с пустым `assignments` — снять все роли (200), инвариант «один A» не про пустой набор."""
    task = _task()
    service, repo = _service([task])
    app = _guarded_app(service, actor=_actor(), task=task)

    async with _client(app) as client:
        response = await client.put(
            f"/api/tasks/{task.id}/roles", json={"assignments": []}
        )

    assert response.status_code == 200, response.text
    assert response.json()["assignments"] == []
    assert repo.replace_calls == 1


@pytest.mark.asyncio
async def test_put_roles_404_for_unknown_task():
    """PUT по несуществующей задаче — 404, не 422."""
    service, _repo = _service([])
    payload = {"assignments": [{"role": "accountable", "section_code": "АР"}]}
    app = _guarded_app(service, actor=_actor(), task=None)
    async with _client(app) as client:
        response = await client.put(f"/api/tasks/{uuid4()}/roles", json=payload)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_roles_of_foreign_project_task_404():
    """Задача чужого проекта (нет членства) — 404 с общим телом, не 200."""
    task = _task()
    service, repo = _service([task])
    app = _guarded_app(service, actor=_actor(), task=task, member=False)

    async with _client(app) as client:
        get_response = await client.get(f"/api/tasks/{task.id}/roles")
        put_response = await client.put(
            f"/api/tasks/{task.id}/roles",
            json={"assignments": [{"role": "accountable", "section_code": "АР"}]},
        )

    assert get_response.status_code == 404, get_response.text
    assert get_response.json()["detail"] == NOT_FOUND_DETAIL
    assert put_response.status_code == 404, put_response.text
    assert put_response.json()["detail"] == NOT_FOUND_DETAIL
    # Отказ изоляции случился до сервиса: роли не тронуты.
    assert repo.replace_calls == 0
