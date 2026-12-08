"""Тесты сервисной поверхности `/api/agent-gateway/*` (backend, без MCP).

Периметр: нет токена → 401, битая подпись → 401, валидный токен без scope →
403 (`RfiService.create` не вызван), полный scope → 201. httpx.AsyncClient +
ASGITransport (FastAPI 0.143.x несовместим с TestClient).
"""

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.dependencies import (
    get_agent_log_service,
    get_app_settings,
    get_db_session,
    get_rfi_agent_service,
    get_rfi_service,
)
from backend.src.adapters.api.routes.agent_gateway import (
    router as agent_gateway_router,
)
from backend.src.adapters.security.gateway_token import issue_gateway_token
from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.task import Task
from backend.src.domain.services.agent_log_service import AgentLogService
from backend.src.domain.value_objects.enums import RfiState

SECRET = "test-gateway-secret"
ALL_SCOPES = [
    "rfi:read",
    "rfi:write",
    "agentlog:read",
    "agentlog:write",
]


def _token(scopes: list[str], secret: str = SECRET) -> str:
    return issue_gateway_token(secret=secret, scopes=scopes)


def _headers(scopes: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(scopes)}"}


def _make_rfi(project_id: UUID) -> Task:
    now = datetime.now(UTC)
    return Task(
        id=uuid4(),
        project_id=project_id,
        title="RFI от агента",
        is_rfi=True,
        rfi_state=RfiState.OPEN,
        rfi_due_date=date(2026, 12, 31),
        rfi_cause_decision_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


class _FakeAgentLogRepo:
    """In-memory AgentLogRepository: сохраняет записи для проверки."""

    def __init__(self) -> None:
        self.saved: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        entry.created_at = datetime.now(UTC)
        self.saved.append(entry)
        return entry


@pytest.fixture
def rfi_agent_service() -> AsyncMock:
    service = AsyncMock()
    service.list_overdue = AsyncMock(return_value=[])
    service.list_log = AsyncMock(return_value=[])
    return service


@pytest.fixture
def rfi_service() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def log_repo() -> _FakeAgentLogRepo:
    return _FakeAgentLogRepo()


@pytest.fixture
def gateway_app(
    rfi_agent_service: AsyncMock,
    rfi_service: AsyncMock,
    log_repo: _FakeAgentLogRepo,
) -> FastAPI:
    app = FastAPI()
    app.include_router(agent_gateway_router)

    async def _empty_session():
        yield None

    app.dependency_overrides[get_db_session] = _empty_session
    app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET
    )
    app.dependency_overrides[get_rfi_agent_service] = lambda: rfi_agent_service
    app.dependency_overrides[get_rfi_service] = lambda: rfi_service
    app.dependency_overrides[get_agent_log_service] = (
        lambda: AgentLogService(repository=log_repo)
    )
    return app


@pytest.fixture
async def client(gateway_app: FastAPI):
    transport = ASGITransport(app=gateway_app)
    async with AsyncClient(
        transport=transport, base_url="http://test"
    ) as async_client:
        yield async_client

    gateway_app.dependency_overrides.clear()


# ---------- 401: нет токена / битая подпись / секрет не задан ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "url", "payload"),
    [
        ("GET", "/api/agent-gateway/rfis/overdue", None),
        ("GET", "/api/agent-gateway/agent-log", None),
        ("POST", "/api/agent-gateway/rfis", {"title": "x"}),
        ("POST", "/api/agent-gateway/agent-log", {"message": "x"}),
    ],
)
async def test_all_gateway_routes_require_token(client, method, url, payload):
    """Без Bearer-токена все четыре роута — 401."""
    request_url = f"{url}?project_id={uuid4()}" if "overdue" in url else url
    response = await client.request(method, request_url, json=payload)

    assert response.status_code == 401, f"{method} {url}"


@pytest.mark.asyncio
async def test_overdue_bad_signature_401(client, rfi_agent_service):
    """Токен подписан другим секретом — 401, сервис не вызван."""
    token = _token(["rfi:read"], secret="other-secret")
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_disabled_surface_when_secret_empty(
    client, gateway_app, rfi_agent_service
):
    """GATEWAY_TOKEN_SECRET пуст — сервисная поверхность выключена (401)."""
    gateway_app.dependency_overrides[get_app_settings] = lambda: (
        SimpleNamespace(GATEWAY_TOKEN_SECRET="")
    )
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={uuid4()}",
        headers=_headers(["rfi:read"]),
    )

    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


# ---------- 403: валидный токен без нужного scope ----------


@pytest.mark.asyncio
async def test_create_rfi_without_write_scope_403(client, rfi_service):
    """Только rfi:read — 403 `scope required: rfi:write`, create не вызван."""
    project_id = uuid4()
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(["rfi:read"]),
        json={"project_id": str(project_id), "title": "Нельзя"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "scope required: rfi:write"
    rfi_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_overdue_without_read_scope_403(client, rfi_agent_service):
    """Только agentlog:read — 403 на просрочке, list_overdue не вызван."""
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={uuid4()}",
        headers=_headers(["agentlog:read"]),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "scope required: rfi:read"
    rfi_agent_service.list_overdue.assert_not_awaited()


# ---------- 200/201: полный scope ----------


@pytest.mark.asyncio
async def test_overdue_with_read_scope_200(client, rfi_agent_service):
    """rfi:read — проекция просрочки (без полных текстов)."""
    project_id = uuid4()
    rfi_agent_service.list_overdue.return_value = [_make_rfi(project_id)]

    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={project_id}",
        headers=_headers(["rfi:read"]),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body[0]) == {
        "id",
        "project_id",
        "title",
        "rfi_due_date",
        "rfi_state",
    }
    rfi_agent_service.list_overdue.assert_awaited_once_with(project_id)


@pytest.mark.asyncio
async def test_overdue_domain_error_400(client, rfi_agent_service):
    """ValueError домена → 400."""
    rfi_agent_service.list_overdue.side_effect = ValueError("Проект не найден")

    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={uuid4()}",
        headers=_headers(["rfi:read"]),
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_agent_log_with_read_scope_200(client, rfi_agent_service):
    """agentlog:read — журнал с фильтром проекта и лимитом."""
    project_id = uuid4()
    rfi_agent_service.list_log.return_value = [
        AgentLogEntry(
            action="notify",
            agent_name="rfi_agent",
            project_id=project_id,
            result="success",
            created_at=datetime.now(UTC),
        )
    ]

    response = await client.get(
        f"/api/agent-gateway/agent-log?project_id={project_id}&limit=5",
        headers=_headers(["agentlog:read"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()[0]["action"] == "notify"
    rfi_agent_service.list_log.assert_awaited_once_with(
        project_id=project_id, limit=5
    )


@pytest.mark.asyncio
async def test_create_rfi_with_write_scope_201(client, rfi_service):
    """rfi:write — 201, `RfiService.create` получает поля payload 1:1."""
    project_id = uuid4()
    decision_id = uuid4()
    rfi_service.create.return_value = _make_rfi(project_id)

    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(ALL_SCOPES),
        json={
            "project_id": str(project_id),
            "title": "RFI от агента",
            "rfi_cause_decision_id": str(decision_id),
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["project_id"] == str(project_id)
    assert body["title"] == "RFI от агента"
    assert body["rfi_state"] == "open"
    rfi_service.create.assert_awaited_once_with(
        project_id=project_id,
        title="RFI от агента",
        rfi_cause_decision_id=decision_id,
        rfi_cause_goal_id=None,
        rfi_due_date=None,
        rfi_state=RfiState.OPEN,
        deadline=None,
        assignee_id=None,
        is_complex=False,
    )


@pytest.mark.asyncio
async def test_create_rfi_domain_error_400(client, rfi_service):
    """ValueError домена → 400."""
    rfi_service.create.side_effect = ValueError("Нужна причина RFI")

    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(ALL_SCOPES),
        json={"project_id": str(uuid4()), "title": "Без причины"},
    )

    assert response.status_code == 400
    assert "причина" in response.json()["detail"]


@pytest.mark.asyncio
async def test_notify_writes_agent_log_with_notify_action(client, log_repo):
    """agentlog:write — 201, запись `action="notify"` + evidence.message."""
    project_id = uuid4()
    entity_id = uuid4()

    response = await client.post(
        "/api/agent-gateway/agent-log",
        headers=_headers(["agentlog:write"]),
        json={
            "project_id": str(project_id),
            "entity_type": "rfi",
            "entity_id": str(entity_id),
            "message": "RFI просрочен",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action"] == "notify"
    assert body["agent_name"] == "rfi_agent"
    assert body["evidence"] == {"message": "RFI просрочен"}

    assert len(log_repo.saved) == 1
    entry = log_repo.saved[0]
    assert entry.action == "notify"
    assert entry.project_id == project_id
    assert entry.entity_type == "rfi"
    assert entry.entity_id == entity_id
    assert entry.result == "success"


@pytest.mark.asyncio
async def test_notify_without_message_has_no_evidence(client, log_repo):
    """Пустой message — evidence=None (не пишем пустой объект)."""
    response = await client.post(
        "/api/agent-gateway/agent-log",
        headers=_headers(["agentlog:write"]),
        json={},
    )

    assert response.status_code == 201, response.text
    assert log_repo.saved[0].evidence is None
    assert response.json()["evidence"] is None
