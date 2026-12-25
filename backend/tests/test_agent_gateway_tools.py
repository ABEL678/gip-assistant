"""Тесты сервисных инструментов GIP (4.1–4.2): JWT, scopes, периметр, HITL, аудит."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    get_app_settings,
    get_db_session,
    get_project_repo,
    get_rfi_agent_service,
    get_task_repo,
)
from backend.src.adapters.api.gateway_auth import get_gateway_service_token_repo
from backend.src.adapters.api.routes.agent_gateway_tools import (
    SCOPE_PROJECT_READ,
    SCOPE_RFI_READ,
    SCOPE_TASKS_READ,
    SCOPE_TASKS_WRITE,
    get_agent_tool_audit_repo,
)
from backend.src.adapters.api.routes.agent_gateway_tools import (
    router as agent_tools_router,
)
from backend.src.adapters.security.gateway_token import issue_service_token
from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.entities.mcp_security import GatewayServiceToken
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import StageType, TaskStatus
from backend.tests.mcp_security_utils import FakeProjectRepo, FakeServiceTokenRepo

SECRET = "test-gateway-secret"
ISSUER = "gip-assistant"
SERVICE_AUD = "gip-backend"
PROJECT_ID = uuid4()
OTHER_PROJECT_ID = uuid4()
EXTERNAL_ID = "sod-ext-1"
ALL_SCOPES = [
    SCOPE_PROJECT_READ,
    SCOPE_TASKS_READ,
    SCOPE_RFI_READ,
    SCOPE_TASKS_WRITE,
]


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class FakeTaskRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, Task] = {}
        self.save_calls = 0
        self.list_calls = 0

    async def get_by_id(self, task_id: UUID):
        return self.items.get(task_id)

    async def get_by_project(self, project_id: UUID, limit: int = 500, **kwargs):
        self.list_calls += 1
        return [t for t in self.items.values() if t.project_id == project_id][:limit]

    async def save(self, task: Task) -> Task:
        self.save_calls += 1
        self.items[task.id] = task
        return task


class FakeAuditRepo:
    """Журнал аудита + эмуляция частичного UNIQUE (project_id, idempotency_key_hash)."""

    def __init__(self) -> None:
        self.entries: list = []
        self.hide_next_find = False
        self.integrity_errors = 0

    async def add(self, entry):
        if entry.idempotency_key_hash is not None and any(
            e.project_id == entry.project_id
            and e.idempotency_key_hash == entry.idempotency_key_hash
            for e in self.entries
        ):
            # Гонка: параллельный запрос уже записал ключ
            # (uq_agent_tool_audit_idem) — как IntegrityError у Postgres.
            self.integrity_errors += 1
            raise IntegrityError(
                "INSERT INTO agent_tool_audit",
                {},
                Exception('duplicate key violates "uq_agent_tool_audit_idem"'),
            )
        self.entries.append(entry)
        return entry

    async def find_by_idempotency_key(self, project_id: UUID, key_hash: str):
        if self.hide_next_find:
            # Гонка: проверка «до» победителя — его запись ещё не видна.
            self.hide_next_find = False
            return None
        for entry in self.entries:
            if (
                entry.project_id == project_id
                and entry.idempotency_key_hash == key_hash
                and entry.status == "ok"
            ):
                return entry
        return None


class _FakeSavepoint:
    """Эмуляция SAVEPOINT: при исключении откатывает изменения фейковых хранилищ."""

    def __init__(self, session: _FakeSession) -> None:
        self._session = session
        self._tasks_before: dict[UUID, Task] = {}
        self._save_calls_before = 0
        self._audit_len_before = 0

    async def __aenter__(self):
        stores = self._session.stores
        self._tasks_before = dict(stores.tasks.items)
        self._save_calls_before = stores.tasks.save_calls
        self._audit_len_before = len(stores.audit.entries)
        self._session.nested_calls += 1
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            stores = self._session.stores
            stores.tasks.items = self._tasks_before
            stores.tasks.save_calls = self._save_calls_before
            stores.audit.entries = stores.audit.entries[: self._audit_len_before]
            self._session.rollbacks += 1
        return False


class _FakeSession:
    """Мини-сессия для тестов: только SAVEPOINT (`begin_nested`), без commit."""

    def __init__(self, stores: Stores) -> None:
        self.stores = stores
        self.nested_calls = 0
        self.rollbacks = 0

    def begin_nested(self) -> _FakeSavepoint:
        return _FakeSavepoint(self)


class FakeRfiService:
    def __init__(self, items=None) -> None:
        self.items = items or []
        self.calls = 0

    async def list_overdue(self, project_id: UUID):
        self.calls += 1
        return self.items


class Stores:
    def __init__(self) -> None:
        self.service_tokens = FakeServiceTokenRepo()
        self.projects = FakeProjectRepo()
        self.tasks = FakeTaskRepo()
        self.audit = FakeAuditRepo()
        self.rfis = FakeRfiService()
        self.session = _FakeSession(self)
        self.projects.items[PROJECT_ID] = SimpleNamespace(
            id=PROJECT_ID, name="Проект GIP", code="P-1", stage=StageType.PD
        )

    def mint(self, scopes: list[str] | None = None, secret: str = SECRET) -> tuple[str, UUID]:
        now = _now()
        jti = uuid4()
        effective = list(ALL_SCOPES if scopes is None else scopes)
        token = issue_service_token(
            secret,
            jti=jti,
            subject="sod-agent-builder",
            scopes=effective,
            ttl_seconds=3600,
            issuer=ISSUER,
            audience=SERVICE_AUD,
            now=now,
        )
        self.service_tokens.items[jti] = GatewayServiceToken(
            jti=jti,
            subject="sod-agent-builder",
            scopes=effective,
            expires_at=now + timedelta(seconds=3600),
        )
        return token, jti


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET,
        GATEWAY_TOKEN_ISSUER=ISSUER,
        GATEWAY_AGENT_AUDIENCE="gip-mcp-gateway",
        GATEWAY_SERVICE_AUDIENCE=SERVICE_AUD,
        SOD_AGENT_BUILDER_PROJECT_MAP=f"{PROJECT_ID}={EXTERNAL_ID}",
    )


def _app(stores: Stores, settings=None) -> FastAPI:
    app = FastAPI()
    app.include_router(agent_tools_router)
    app.dependency_overrides[get_app_settings] = lambda: settings or _settings()
    app.dependency_overrides[get_db_session] = lambda: stores.session
    app.dependency_overrides[get_gateway_service_token_repo] = (
        lambda: stores.service_tokens
    )
    app.dependency_overrides[get_project_repo] = lambda: stores.projects
    app.dependency_overrides[get_task_repo] = lambda: stores.tasks
    app.dependency_overrides[get_rfi_agent_service] = lambda: stores.rfis
    app.dependency_overrides[get_agent_tool_audit_repo] = lambda: stores.audit
    return app


async def _call(
    app: FastAPI,
    method: str,
    path: str,
    *,
    token: str | None = None,
    json=None,
    headers=None,
):
    all_headers = dict(headers or {})
    if token is not None:
        all_headers["Authorization"] = f"Bearer {token}"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=json, headers=all_headers)


def _tasks_url(project_id: UUID = PROJECT_ID) -> str:
    return f"/api/agent-gateway/agent-tools/projects/{project_id}/tasks"


def _project_url(project_id: UUID = PROJECT_ID) -> str:
    return f"/api/agent-gateway/agent-tools/projects/{project_id}"


def _task(**overrides) -> Task:
    values = {
        "project_id": PROJECT_ID,
        "title": "Задача",
        "status": TaskStatus.IN_PROGRESS,
        "deadline": date(2026, 12, 31),
    }
    values.update(overrides)
    return Task(**values)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", _project_url(), None),
        ("GET", _tasks_url(), None),
        ("GET", f"{_tasks_url()}/{uuid4()}", None),
        ("GET", f"{_project_url()}/rfis/overdue", None),
        ("POST", _tasks_url(), {"approval_id": "a-1", "title": "T"}),
        ("PATCH", f"{_tasks_url()}/{uuid4()}", {"approval_id": "a-1", "title": "T"}),
    ],
)
async def test_all_routes_require_service_token(method, path, body):
    stores = Stores()
    response = await _call(_app(stores), method, path, json=body)
    assert response.status_code == 401
    assert stores.audit.entries == []


@pytest.mark.asyncio
async def test_user_jwt_rejected():
    stores = Stores()
    user_token = JoseTokenService(
        secret="user-jwt-secret-0123456789abcdef", expire_minutes=15
    ).create_access_token(uuid4())
    app = _app(stores)
    response = await _call(app, "GET", _project_url(), token=user_token)
    assert response.status_code in (401, 403)
    assert stores.audit.entries == []


@pytest.mark.asyncio
async def test_token_signed_with_other_secret_401():
    stores = Stores()
    token, _ = stores.mint(secret="other-secret")
    response = await _call(_app(stores), "GET", _project_url(), token=token)
    assert response.status_code == 401
    assert stores.audit.entries == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "body", "headers"),
    [
        ("GET", _project_url(), None, {}),
        ("GET", _tasks_url(), None, {}),
        ("GET", f"{_tasks_url()}/{uuid4()}", None, {}),
        ("GET", f"{_project_url()}/rfis/overdue", None, {}),
        ("POST", _tasks_url(), {"approval_id": "a-1", "title": "T"}, {"Idempotency-Key": "k"}),
        ("PATCH", f"{_tasks_url()}/{uuid4()}", {"approval_id": "a-1", "title": "T"}, {"Idempotency-Key": "k"}),
    ],
)
async def test_missing_scope_403_no_data(method, path, body, headers):
    stores = Stores()
    token, _ = stores.mint(scopes=[])
    response = await _call(
        _app(stores), method, path, token=token, json=body, headers=headers
    )
    assert response.status_code == 403
    assert stores.audit.entries == []
    assert stores.tasks.items == {}
    assert stores.tasks.list_calls == 0


@pytest.mark.asyncio
async def test_wrong_scope_403():
    stores = Stores()
    token, _ = stores.mint(scopes=[SCOPE_TASKS_READ])
    response = await _call(_app(stores), "GET", _project_url(), token=token)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_project_outside_binding_404():
    stores = Stores()
    token, _ = stores.mint()
    app = _app(stores)
    for method, path, body, headers in [
        ("GET", _project_url(OTHER_PROJECT_ID), None, {}),
        ("GET", _tasks_url(OTHER_PROJECT_ID), None, {}),
        ("POST", _tasks_url(OTHER_PROJECT_ID), {"approval_id": "a-1", "title": "T"}, {"Idempotency-Key": "k"}),
    ]:
        response = await _call(
            app, method, path, token=token, json=body, headers=headers
        )
        assert response.status_code == 404, (method, path)
    assert stores.audit.entries == []
    assert stores.tasks.items == {}


@pytest.mark.asyncio
async def test_project_read_ok_and_audited():
    stores = Stores()
    token, jti = stores.mint()
    response = await _call(_app(stores), "GET", _project_url(), token=token)
    assert response.status_code == 200
    assert response.json() == {
        "id": str(PROJECT_ID),
        "name": "Проект GIP",
        "code": "P-1",
        "status": "PD",
    }
    assert len(stores.audit.entries) == 1
    entry = stores.audit.entries[0]
    assert entry.tool == "get_project"
    assert entry.operation == "read"
    assert entry.status == "ok"
    assert entry.actor == "sod-agent-builder"
    assert entry.token_jti == jti
    assert entry.project_id == PROJECT_ID
    assert entry.scope == SCOPE_PROJECT_READ
    assert token not in repr(entry)


@pytest.mark.asyncio
async def test_tasks_list_empty_is_success():
    stores = Stores()
    token, _ = stores.mint()
    response = await _call(_app(stores), "GET", _tasks_url(), token=token)
    assert response.status_code == 200
    assert response.json() == []
    assert stores.audit.entries[0].tool == "list_tasks"
    assert stores.audit.entries[0].details == {"count": 0}


@pytest.mark.asyncio
async def test_tasks_list_and_get_task_fields():
    stores = Stores()
    task = _task()
    foreign = _task(project_id=OTHER_PROJECT_ID)
    stores.tasks.items[task.id] = task
    stores.tasks.items[foreign.id] = foreign
    token, _ = stores.mint()
    app = _app(stores)
    listed = await _call(app, "GET", _tasks_url(), token=token)
    assert listed.status_code == 200
    items = listed.json()
    assert [i["id"] for i in items] == [str(task.id)]
    assert items[0]["title"] == "Задача"
    assert items[0]["status"] == "IN_PROGRESS"
    assert items[0]["deadline"] == "2026-12-31"
    one = await _call(app, "GET", f"{_tasks_url()}/{task.id}", token=token)
    assert one.status_code == 200
    assert one.json()["id"] == str(task.id)
    hidden = await _call(app, "GET", f"{_tasks_url()}/{foreign.id}", token=token)
    assert hidden.status_code == 404
    missing = await _call(app, "GET", f"{_tasks_url()}/{uuid4()}", token=token)
    assert missing.status_code == 404
    # 404 по чужой/несуществующей задаче не пишет успешный аудит.
    assert [e.tool for e in stores.audit.entries] == ["list_tasks", "get_task"]


@pytest.mark.asyncio
async def test_overdue_rfis_empty_is_success():
    stores = Stores()
    token, _ = stores.mint()
    response = await _call(
        _app(stores), "GET", f"{_project_url()}/rfis/overdue", token=token
    )
    assert response.status_code == 200
    assert response.json() == []
    assert stores.rfis.calls == 1
    assert stores.audit.entries[0].tool == "list_overdue_rfis"
    assert stores.audit.entries[0].scope == SCOPE_RFI_READ


@pytest.mark.asyncio
async def test_create_task_requires_approval_id_422():
    stores = Stores()
    token, _ = stores.mint()
    response = await _call(
        _app(stores),
        "POST",
        _tasks_url(),
        token=token,
        json={"title": "Без одобрения"},
        headers={"Idempotency-Key": "k-1"},
    )
    assert response.status_code == 422
    assert stores.tasks.items == {}
    assert stores.audit.entries == []


@pytest.mark.asyncio
async def test_create_task_requires_idempotency_key_422():
    stores = Stores()
    token, _ = stores.mint()
    response = await _call(
        _app(stores),
        "POST",
        _tasks_url(),
        token=token,
        json={"approval_id": "a-1", "title": "T"},
    )
    assert response.status_code == 422
    assert stores.tasks.items == {}
    assert stores.audit.entries == []


@pytest.mark.asyncio
async def test_create_task_success_writes_audit():
    stores = Stores()
    token, jti = stores.mint()
    response = await _call(
        _app(stores),
        "POST",
        _tasks_url(),
        token=token,
        json={
            "approval_id": "approval-77",
            "title": "Новая задача",
            "description": "описание",
            "deadline": "2027-01-15",
        },
        headers={"Idempotency-Key": "raw-key-1"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Новая задача"
    assert body["status"] == "NOT_STARTED"
    assert body["deadline"] == "2027-01-15"
    assert body["project_id"] == str(PROJECT_ID)
    saved = stores.tasks.items[UUID(body["id"])]
    assert saved.project_id == PROJECT_ID
    assert saved.source == "agent_gateway"
    assert len(stores.audit.entries) == 1
    entry = stores.audit.entries[0]
    assert entry.tool == "create_task"
    assert entry.operation == "write"
    assert entry.status == "ok"
    assert entry.actor == "sod-agent-builder"
    assert entry.token_jti == jti
    assert entry.project_id == PROJECT_ID
    assert entry.approval_id == "approval-77"
    assert entry.entity_type == "task"
    assert entry.entity_id == saved.id
    assert entry.scope == SCOPE_TASKS_WRITE
    assert entry.idempotency_key_hash is not None
    assert "raw-key-1" not in repr(entry)
    assert entry.response["id"] == str(saved.id)


@pytest.mark.asyncio
async def test_repeat_key_returns_same_task_no_duplicate():
    stores = Stores()
    token, _ = stores.mint()
    app = _app(stores)
    payload = {"approval_id": "a-1", "title": "Один раз"}
    first = await _call(
        app, "POST", _tasks_url(), token=token, json=payload,
        headers={"Idempotency-Key": "same-key"},
    )
    second = await _call(
        app, "POST", _tasks_url(), token=token, json=payload,
        headers={"Idempotency-Key": "same-key"},
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    assert len(stores.tasks.items) == 1
    assert stores.tasks.save_calls == 1
    statuses = [e.status for e in stores.audit.entries]
    assert statuses == ["ok", "replayed"]
    assert stores.audit.entries[1].details == {
        "replayed_of": str(stores.audit.entries[0].id)
    }


@pytest.mark.asyncio
async def test_create_task_idempotency_race_returns_replay_not_500():
    """F-6а: IntegrityError на вставке ключа → SAVEPOINT откатан, ответ replay."""
    stores = Stores()
    token, _ = stores.mint()
    app = _app(stores)
    payload = {"approval_id": "a-race", "title": "Одновременно", "description": "о"}
    winner = await _call(
        app, "POST", _tasks_url(), token=token, json=payload,
        headers={"Idempotency-Key": "race-key-1"},
    )
    assert winner.status_code == 201
    winner_id = winner.json()["id"]
    # Гонка: проверка проигравшего запроса не видит запись победителя,
    # а его вставка ключа упирается в частичный UNIQUE.
    stores.audit.hide_next_find = True
    loser = await _call(
        app, "POST", _tasks_url(), token=token, json=payload,
        headers={"Idempotency-Key": "race-key-1"},
    )
    assert loser.status_code == 201
    assert loser.json()["id"] == winner_id
    assert stores.audit.integrity_errors == 1
    assert stores.session.nested_calls == 2
    assert stores.session.rollbacks == 1
    # Дубля задачи нет: задача проигравшего откачена SAVEPOINT-ом.
    assert len(stores.tasks.items) == 1
    assert stores.tasks.save_calls == 1
    # Дубля ключа нет: одна ok-запись + аудит replayed.
    statuses = [e.status for e in stores.audit.entries]
    assert statuses == ["ok", "replayed"]
    assert stores.audit.entries[1].details == {
        "replayed_of": str(stores.audit.entries[0].id)
    }


@pytest.mark.asyncio
async def test_create_task_idempotency_race_other_body_409():
    """F-6а: гонка с тем же ключом и другим телом → 409, не 500."""
    stores = Stores()
    token, _ = stores.mint()
    app = _app(stores)
    winner = await _call(
        app, "POST", _tasks_url(), token=token,
        json={"approval_id": "a-race", "title": "Первое"},
        headers={"Idempotency-Key": "race-key-2"},
    )
    assert winner.status_code == 201
    stores.audit.hide_next_find = True
    loser = await _call(
        app, "POST", _tasks_url(), token=token,
        json={"approval_id": "a-race", "title": "Другое"},
        headers={"Idempotency-Key": "race-key-2"},
    )
    assert loser.status_code == 409
    assert stores.audit.integrity_errors == 1
    assert stores.session.rollbacks == 1
    assert len(stores.tasks.items) == 1
    assert [e.status for e in stores.audit.entries] == ["ok"]


@pytest.mark.asyncio
async def test_repeat_key_different_body_409():
    stores = Stores()
    token, _ = stores.mint()
    app = _app(stores)
    await _call(
        app, "POST", _tasks_url(), token=token,
        json={"approval_id": "a-1", "title": "Первое"},
        headers={"Idempotency-Key": "k-conflict"},
    )
    response = await _call(
        app, "POST", _tasks_url(), token=token,
        json={"approval_id": "a-1", "title": "Другое"},
        headers={"Idempotency-Key": "k-conflict"},
    )
    assert response.status_code == 409
    assert len(stores.tasks.items) == 1


@pytest.mark.asyncio
async def test_update_task_success_writes_audit():
    stores = Stores()
    task = _task(title="Старое")
    stores.tasks.items[task.id] = task
    token, _ = stores.mint()
    response = await _call(
        _app(stores),
        "PATCH",
        f"{_tasks_url()}/{task.id}",
        token=token,
        json={
            "approval_id": "approval-88",
            "title": "Новое",
            "status": "DONE",
            "deadline": "2027-02-01",
        },
        headers={"Idempotency-Key": "upd-1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Новое"
    assert body["status"] == "DONE"
    assert body["deadline"] == "2027-02-01"
    saved = stores.tasks.items[task.id]
    assert saved.title == "Новое"
    assert saved.status == TaskStatus.DONE
    entry = stores.audit.entries[0]
    assert entry.tool == "update_task"
    assert entry.approval_id == "approval-88"
    assert entry.entity_id == task.id
    assert entry.details["fields"] == ["deadline", "status", "title"]
    assert entry.status == "ok"


@pytest.mark.asyncio
async def test_update_task_requires_approval_key_and_changes():
    stores = Stores()
    task = _task()
    stores.tasks.items[task.id] = task
    token, _ = stores.mint()
    app = _app(stores)
    url = f"{_tasks_url()}/{task.id}"
    no_approval = await _call(
        app, "PATCH", url, token=token, json={"title": "X"},
        headers={"Idempotency-Key": "u-1"},
    )
    assert no_approval.status_code == 422
    no_key = await _call(
        app, "PATCH", url, token=token,
        json={"approval_id": "a-1", "title": "X"},
    )
    assert no_key.status_code == 422
    no_changes = await _call(
        app, "PATCH", url, token=token,
        json={"approval_id": "a-1"},
        headers={"Idempotency-Key": "u-2"},
    )
    assert no_changes.status_code == 422
    assert stores.tasks.save_calls == 0
    assert stores.audit.entries == []


@pytest.mark.asyncio
async def test_update_repeat_key_applies_once():
    stores = Stores()
    task = _task(title="A")
    stores.tasks.items[task.id] = task
    token, _ = stores.mint()
    app = _app(stores)
    url = f"{_tasks_url()}/{task.id}"
    payload = {"approval_id": "a-9", "title": "B"}
    first = await _call(
        app, "PATCH", url, token=token, json=payload,
        headers={"Idempotency-Key": "upd-same"},
    )
    second = await _call(
        app, "PATCH", url, token=token, json=payload,
        headers={"Idempotency-Key": "upd-same"},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    assert stores.tasks.save_calls == 1
    assert stores.tasks.items[task.id].title == "B"


@pytest.mark.asyncio
async def test_update_task_idempotency_race_returns_replay_not_500():
    """F-6а (PATCH): IntegrityError на вставке ключа → откат SAVEPOINT, replay."""
    stores = Stores()
    task = _task(title="A")
    stores.tasks.items[task.id] = task
    token, _ = stores.mint()
    app = _app(stores)
    url = f"{_tasks_url()}/{task.id}"
    payload = {"approval_id": "a-race", "title": "B"}
    winner = await _call(
        app, "PATCH", url, token=token, json=payload,
        headers={"Idempotency-Key": "upd-race"},
    )
    assert winner.status_code == 200
    stores.audit.hide_next_find = True
    loser = await _call(
        app, "PATCH", url, token=token, json=payload,
        headers={"Idempotency-Key": "upd-race"},
    )
    assert loser.status_code == 200
    assert loser.json() == winner.json()
    assert stores.audit.integrity_errors == 1
    assert stores.session.nested_calls == 2
    assert stores.session.rollbacks == 1
    assert stores.tasks.save_calls == 1
    assert stores.tasks.items[task.id].title == "B"
    statuses = [e.status for e in stores.audit.entries]
    assert statuses == ["ok", "replayed"]
    assert stores.audit.entries[1].details == {
        "replayed_of": str(stores.audit.entries[0].id)
    }


@pytest.mark.asyncio
async def test_update_task_outside_project_404_and_audited_error():
    stores = Stores()
    foreign = _task(project_id=OTHER_PROJECT_ID, title="Чужая")
    stores.tasks.items[foreign.id] = foreign
    token, _ = stores.mint()
    response = await _call(
        _app(stores),
        "PATCH",
        f"{_tasks_url()}/{foreign.id}",
        token=token,
        json={"approval_id": "a-1", "title": "Взлом"},
        headers={"Idempotency-Key": "u-x"},
    )
    assert response.status_code == 404
    assert stores.tasks.items[foreign.id].title == "Чужая"
    assert stores.tasks.save_calls == 0
    entry = stores.audit.entries[0]
    assert entry.status == "error"
    assert entry.error_code == "task_not_found"


@pytest.mark.asyncio
async def test_no_delete_route():
    stores = Stores()
    task = _task()
    stores.tasks.items[task.id] = task
    token, _ = stores.mint()
    response = await _call(
        _app(stores), "DELETE", f"{_tasks_url()}/{task.id}", token=token
    )
    assert response.status_code == 405
    assert task.id in stores.tasks.items
