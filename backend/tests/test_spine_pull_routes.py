"""Роут-тесты pull К3/К4/К5 (шаг 5.3, тесты 30–35)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_project_member_repo,
    get_project_repo,
    get_release_stage_repo,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.value_objects.enums import UserRole
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    K3PullResult,
    K4PullResult,
    K5PullResult,
)

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)


def _user(role: UserRole) -> User:
    return User(id=uuid4(), name="Test", role=role)


def _result(contract: str, status: str = PULL_STATUS_OK):
    kwargs = dict(
        status=status,
        accepted=1 if status == PULL_STATUS_OK else 0,
        duplicates=0,
        diagnostics=[] if status == PULL_STATUS_OK else ["откат версии"],
        payload_version="k3-sets-v1.abc123abc123",
        fetched_at=datetime.now(UTC),
    )
    if contract == "K3":
        return K3PullResult(**kwargs)
    if contract == "K4":
        return K4PullResult(**kwargs)
    return K5PullResult(**kwargs)


class _PullStub:
    def __init__(self, result=None, *, exc: Exception | None = None) -> None:
        self.result = result
        self.exc = exc
        self.calls: list[UUID] = []

    async def _run(self, stage_id):
        self.calls.append(stage_id)
        if self.exc is not None:
            raise self.exc
        return self.result

    async def pull_k3(self, stage_id):
        return await self._run(stage_id)

    async def pull_k4(self, stage_id):
        return await self._run(stage_id)

    async def pull_k5(self, stage_id):
        return await self._run(stage_id)


class _StageStub:
    """Этап существует: pull-роут проверяет 404 до вызова сервиса."""

    def __init__(self) -> None:
        self.project_id = uuid4()

    async def get(self, stage_id):
        return SimpleNamespace(project_id=self.project_id)


class _ProjectRepoStub:
    def __init__(self, owner_id: UUID) -> None:
        self.owner_id = owner_id

    async def get_by_id(self, project_id):
        return SimpleNamespace(
            id=project_id, owner_user_id=self.owner_id
        )


class _MemberRepoStub:
    """Членство актора в проекте этапа (R2.3): доступ решает `project_members`.

    Без этой строки `_ensure_stage_access` отвергает запрос (404): в тестах
    нет данных `project_members`, а политика fail-closed. Тестируется
    поведение pull-роутов, а не изоляция, поэтому членство подставляется —
    сама изоляция проверяется в `test_membership_isolation.py`.
    """

    def __init__(self, user_id: UUID) -> None:
        self.user_id = user_id

    async def get_by_project_and_user(self, project_id, user_id):
        return SimpleNamespace(project_id=project_id, user_id=user_id or self.user_id)


def _app(user: User | None, service: _PullStub) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    if user is not None:
        from backend.src.adapters.api.access import enforce_ownership

        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[enforce_ownership] = lambda: None
        app.dependency_overrides[get_project_repo] = lambda: _ProjectRepoStub(
            user.id
        )
        app.dependency_overrides[get_project_member_repo] = lambda: (
            _MemberRepoStub(user.id)
        )
    app.dependency_overrides[get_spine_sync_service] = lambda: service
    app.dependency_overrides[get_release_stage_repo] = lambda: _StageStub()
    register_spine_exception_handlers(app)
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k3_without_jwt_401():
    service = _PullStub(_result("K3"))
    app = _app(None, service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k3", json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 401
    assert service.calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k4_non_gip_403():
    service = _PullStub(_result("K4"))
    app = _app(_user(UserRole.OBSERVER), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k4", json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 403
    assert service.calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k5_gip_200_no_uuid():
    service = _PullStub(_result("K5"))
    app = _app(_user(UserRole.GIP), service)
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k5", json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["contract"] == "K5"
    assert _UUID_RE.findall(response.text) == []
    assert service.calls == [stage_id]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k3_rejected_422_no_uuid():
    service = _PullStub(_result("K3", PULL_STATUS_REJECTED))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k3", json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "rejected"
    assert body["diagnostics"]
    assert _UUID_RE.findall(response.text) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sod_unavailable_503():
    service = _PullStub(exc=SpineUnavailableError("HTTP 500: boom"))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k3", json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 503
    assert response.status_code != 202


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_401_is_not_logged():
    """401 отсекается зависимостью до сервиса: журнал не пишется (§2.3)."""
    service = _PullStub(_result("K3"))
    app = _app(None, service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k3", json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 401
    assert service.calls == []
