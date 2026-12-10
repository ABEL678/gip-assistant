"""Тесты роутов агента RFI (6.12e): 3 эндпоинта, коды ошибок, 401.

httpx.AsyncClient + ASGITransport (FastAPI 0.143.x несовместим с TestClient).
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_db_session,
)
from backend.src.adapters.api.routes.agents import router as agents_router
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.rfi_agent_service import RfiAgentRunResult
from backend.src.domain.value_objects.enums import RfiState, UserRole

TODAY = date(2026, 12, 8)


def _make_task(
    *,
    project_id=None,
    state: RfiState = RfiState.ESCALATED,
    due: date = date(2026, 12, 1),
    title: str = "RFI",
) -> Task:
    return Task(
        id=uuid4(),
        project_id=project_id or uuid4(),
        title=title,
        is_rfi=True,
        rfi_state=state,
        rfi_due_date=due,
        rfi_cause_decision_id=uuid4(),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


@pytest.fixture
def mock_service() -> AsyncMock:
    service = AsyncMock()
    service.run = AsyncMock()
    service.list_overdue = AsyncMock()
    service.list_log = AsyncMock()
    return service


@pytest.fixture
def user() -> User:
    """ГИП: ручной запуск агента — мутация (`POST`), матрица прав (R3.1)
    закрывает её наблюдателю, поэтому роль задаётся явно, а не по умолчанию.
    """
    return User(name="ГИП", email="gip@example.com", role=UserRole.GIP)


@pytest.fixture
async def client(mock_service, user):
    """Клиент с подменёнными зависимостями (auth → фейковый пользователь)."""
    from backend.src.adapters.api.access import enforce_ownership
    from backend.src.adapters.api.dependencies import get_rfi_agent_service

    app = FastAPI()
    app.include_router(agents_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[enforce_ownership] = lambda: None
    app.dependency_overrides[get_rfi_agent_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
async def no_auth_client():
    """Клиент без подмены get_current_user — реальный 401-периметр."""
    app = FastAPI()
    app.include_router(agents_router)

    async def _empty_session():
        yield None

    # Сессия БД не нужна: 401 отдаётся до обращения к данным.
    app.dependency_overrides[get_db_session] = _empty_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ---------- POST /api/agents/rfi/run ----------


@pytest.mark.asyncio
async def test_run_returns_result(client, mock_service, user):
    """POST /run — 200, итог запуска и эскалированные RFI."""
    project_id = uuid4()
    escalated = _make_task(project_id=project_id)
    mock_service.run.return_value = RfiAgentRunResult(
        project_id=project_id,
        checked=2,
        escalated=(escalated,),
        failed=(),
        log_id=uuid4(),
    )

    response = await client.post(
        f"/api/agents/rfi/run?project_id={project_id}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["agent_name"] == "rfi_agent"
    assert body["project_id"] == str(project_id)
    assert body["checked"] == 2
    assert [r["id"] for r in body["escalated"]] == [str(escalated.id)]
    assert body["escalated"][0]["rfi_state"] == "escalated"
    assert body["failed"] == []
    assert body["log_id"] is not None
    # Запуск от имени пользователя-инициатора
    assert mock_service.run.call_args.kwargs["actor_user_id"] == user.id


@pytest.mark.asyncio
async def test_run_domain_error_400(client, mock_service):
    """POST /run — ValueError домена → 400."""
    mock_service.run.side_effect = ValueError("Действие вне границ")

    response = await client.post(f"/api/agents/rfi/run?project_id={uuid4()}")

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_run_conflict_409(client, mock_service):
    """POST /run — IntegrityError → 409."""
    mock_service.run.side_effect = IntegrityError("insert", {}, Exception())

    response = await client.post(f"/api/agents/rfi/run?project_id={uuid4()}")

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_run_without_project_422(client, mock_service):
    """POST /run без project_id — 422 (project_id обязателен)."""
    response = await client.post("/api/agents/rfi/run")

    assert response.status_code == 422


# ---------- GET /api/agents/rfi/overdue ----------


@pytest.mark.asyncio
async def test_overdue_returns_projection(client, mock_service):
    """GET /overdue — 200, проекция: id, title, срок, состояние."""
    project_id = uuid4()
    mock_service.list_overdue.return_value = [
        _make_task(project_id=project_id, state=RfiState.OPEN)
    ]

    response = await client.get(
        f"/api/agents/rfi/overdue?project_id={project_id}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert set(body[0]) == {
        "id",
        "project_id",
        "title",
        "rfi_due_date",
        "rfi_state",
    }
    assert body[0]["rfi_state"] == "open"
    mock_service.list_overdue.assert_awaited_once_with(project_id)


@pytest.mark.asyncio
async def test_overdue_domain_error_400(client, mock_service):
    """GET /overdue — ValueError → 400."""
    mock_service.list_overdue.side_effect = ValueError("Проект не найден")

    response = await client.get(f"/api/agents/rfi/overdue?project_id={uuid4()}")

    assert response.status_code == 400


# ---------- GET /api/agents/rfi/log ----------


@pytest.mark.asyncio
async def test_log_returns_entries(client, mock_service):
    """GET /log — 200, журнал с фильтром проекта и лимитом."""
    from backend.src.domain.entities.agent_log import AgentLogEntry

    project_id = uuid4()
    mock_service.list_log.return_value = [
        AgentLogEntry(
            action="run",
            agent_name="rfi_agent",
            project_id=project_id,
            entity_type="project",
            entity_id=project_id,
            result="success",
            evidence={"checked": 1, "escalated": 1, "failed": 0},
            created_at=datetime.now(UTC),
        )
    ]

    response = await client.get(
        f"/api/agents/rfi/log?project_id={project_id}&limit=5"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body[0]["action"] == "run"
    assert body[0]["agent_name"] == "rfi_agent"
    assert body[0]["result"] == "success"
    assert body[0]["evidence"]["escalated"] == 1
    mock_service.list_log.assert_awaited_once_with(
        project_id=project_id, limit=5
    )


@pytest.mark.asyncio
async def test_log_without_project_id(client, mock_service):
    """GET /log без project_id — журнал по всем проектам, limit по умолчанию."""
    mock_service.list_log.return_value = []

    response = await client.get("/api/agents/rfi/log")

    assert response.status_code == 200
    assert response.json() == []
    mock_service.list_log.assert_awaited_once_with(
        project_id=None, limit=50
    )


@pytest.mark.asyncio
async def test_log_invalid_limit_422(client, mock_service):
    """GET /log с limit вне диапазона — 422."""
    response = await client.get("/api/agents/rfi/log?limit=0")

    assert response.status_code == 422


# ---------- периметр: без токена ----------


@pytest.mark.asyncio
async def test_all_agent_routes_require_token(no_auth_client):
    """Без Bearer-токена все роуты агента RFI — 401."""
    project_id = uuid4()
    requests = [
        ("POST", f"/api/agents/rfi/run?project_id={project_id}", None),
        ("GET", f"/api/agents/rfi/overdue?project_id={project_id}", None),
        ("GET", "/api/agents/rfi/log", None),
    ]

    for method, url, payload in requests:
        response = await no_auth_client.request(method, url, json=payload)
        assert response.status_code == 401, (
            f"{method} {url} -> {response.status_code}"
        )
