"""Роут-тесты спайна (5.2, тесты 26–27): auth/роли и коды ответов."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_management_decision_service,
    get_release_stage_repo,
    get_spine_call_log_repo,
    get_spine_outbox_service,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.external_id_link import (
    ExternalIdLinkConflictError,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import (
    SpineAuthError,
    SpineError,
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
    SpineScopeError,
    SpineUnavailableError,
)
from backend.src.domain.value_objects.enums import (
    ManagementDecisionStatus,
    SpineCallStatus,
    UserRole,
)
from backend.src.domain.value_objects.spine import K1PushResult, K2PushResult


def _user(role: UserRole) -> User:
    return User(id=uuid4(), name="Test", role=role)


class _SyncStub:
    def __init__(self, *, fail_k1: bool = False) -> None:
        self.fail_k1 = fail_k1

    async def push_backlog_items(self, stage_id, **kwargs):
        if self.fail_k1:
            raise ValueError("этап отменён")
        return K1PushResult(
            status=SpineCallStatus.OK, external_ids=["gip-backlog-1"]
        )

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        return K2PushResult(status=SpineCallStatus.OK, external_ids=["gip-stage-1"])


class _DecisionStub:
    def __init__(self, *, status=ManagementDecisionStatus.PROPOSED):
        self.status = status
        self.decision = SimpleNamespace(
            id=uuid4(),
            project_id=uuid4(),
            release_stage_id=uuid4(),
            formulation="Решение по составу работ этапа",
            rationale=None,
            basis="rule",
            basis_ref=None,
            status=status,
            approved_by=None,
            approved_at=None,
            sent_at=None,
            implemented_at=None,
            verified_at=None,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    async def get(self, decision_id):
        return self.decision

    async def approve(self, decision_id, user):
        self.decision.status = ManagementDecisionStatus.APPROVED
        return self.decision

    async def send(self, decision_id, user):
        k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
        k2 = K2PushResult(status=SpineCallStatus.OK, external_ids=["gip-stage-1"])
        return k1, k2, self.decision

    async def mark_implemented(self, decision_id, user):
        raise ValueError("реализованным можно отметить только переданное")

    async def mark_verified(self, decision_id, user):
        raise ValueError("проверенным можно отметить только реализованное")


class _RaisingSyncStub:
    """Сервис синхронизации, который бросает заданную доменную ошибку."""

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    async def push_backlog_items(self, stage_id, **kwargs):
        raise self.exc

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        raise self.exc


class _StageRepoStub:
    async def get(self, stage_id):
        return SimpleNamespace(id=stage_id)


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (SpinePayloadConflictError("idempotency conflict"), 409),
        (ExternalIdLinkConflictError("registry conflict"), 409),
        (SpinePayloadRejectedError("bad payload"), 400),
        (SpineScopeError("forbidden"), 403),
        (SpineAuthError("invalid token"), 502),
        (SpineUnavailableError("timeout"), 202),
    ],
)
async def test_spine_errors_mapped_not_500(exc, expected):
    """Доменные ошибки спайна не превращаются в 500 (аудит 5.2)."""
    gip = _user(UserRole.GIP)
    app = _app(
        gip,
        {
            get_release_stage_repo: lambda: _StageRepoStub(),
            get_spine_sync_service: lambda: _RaisingSyncStub(exc),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync",
            json={"contracts": ["K1"]},
        )
    assert response.status_code == expected, response.text
    assert response.status_code != 500
    if expected == 202:
        assert response.json().get("status") == "queued"

class _LogStub:
    async def list_recent(self, limit=50, *, contract=None, external_id=None):
        return []


class _OutboxStub:
    async def reset_dead(self, call_key):
        return True

    async def process_due(self, limit=10):
        return SimpleNamespace(processed=0, sent=0, failed=0, dead=0, errors=[])


def _app(user: User | None, overrides: dict | None = None) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    if user is not None:
        from backend.src.adapters.api.access import enforce_ownership

        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[enforce_ownership] = lambda: None
    for key, value in (overrides or {}).items():
        app.dependency_overrides[key] = value
    app.dependency_overrides.setdefault(
        get_release_stage_repo, lambda: SimpleNamespace(get=lambda *_: _async(None))
    )
    register_spine_exception_handlers(app)
    return app


async def _async(value):
    return value


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_endpoints_require_auth_and_gip():
    stage_id = uuid4()
    decision_id = uuid4()
    paths = [
        ("post", f"/api/release-stages/{stage_id}/sync", {"contracts": []}),
        ("post", f"/api/management-decisions/{decision_id}/approve", None),
        ("post", f"/api/management-decisions/{decision_id}/send", None),
        ("patch", f"/api/management-decisions/{decision_id}", {"status": "implemented"}),
        ("get", "/api/spine/call-log", None),
        ("post", "/api/spine/outbox/flush", {}),
    ]
    app = _app(None)
    async with _client(app) as client:
        for method, path, body in paths:
            response = await client.request(method, path, json=body)
            assert response.status_code == 401, (path, response.text)

    designer = _user(UserRole.OBSERVER)
    app = _app(
        designer,
        {
            get_spine_sync_service: lambda: _SyncStub(),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        gip_paths = [item for item in paths if item[1] != "/api/spine/call-log"]
        for method, path, body in gip_paths:
            response = await client.request(method, path, json=body)
            assert response.status_code == 403, (path, response.text)
        # call-log — read-эндпоинт, доступен любому аутентифицированному.
        assert (await client.get("/api/spine/call-log")).status_code == 403


@pytest.mark.asyncio(loop_scope="function")
async def test_admin_passes_all_spine_mutations():
    """R2.x: `ADMIN` проходит девять мутаций спайна (аудит R3.1, F3).

    До шага `_require_gip` сравнивал `user.role != GIP`, и администратор
    получал 403 на действиях «вниз», хотя матрица (`ROLE_OPERATIONS`) даёт
    `ADMIN` полный доступ. Тест не проверяет бизнес-исход (404/400/200 — шум
    заглушек), только отсутствие 403: отказ по роли — единственное, что здесь
    измеряется, как и в `test_role_access_matrix.py`.
    """
    stage_id = uuid4()
    decision_id = uuid4()
    paths = [
        ("post", f"/api/release-stages/{stage_id}/sync", {"contracts": []}),
        ("post", f"/api/management-decisions/{decision_id}/approve", None),
        ("post", f"/api/management-decisions/{decision_id}/send", None),
        ("patch", f"/api/management-decisions/{decision_id}", {"status": "implemented"}),
        ("post", "/api/spine/outbox/flush", {}),
        ("post", "/api/spine/pull/k3", {"release_stage_id": str(stage_id)}),
        ("post", "/api/spine/pull/k4", {"release_stage_id": str(stage_id)}),
        ("post", "/api/spine/pull/k5", {"release_stage_id": str(stage_id)}),
    ]
    admin = _user(UserRole.ADMIN)
    assert admin.is_admin is False  # легаси-флаг: привилегия только ролью
    app = _app(
        admin,
        {
            get_spine_sync_service: lambda: _SyncStub(),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        for method, path, body in paths:
            response = await client.request(method, path, json=body)
            assert response.status_code != 403, (path, response.text)
        # Журналы открыты администратору матрицей, а не флагом.
        assert (await client.get("/api/spine/call-log")).status_code == 200


@pytest.mark.asyncio(loop_scope="function")
async def test_sync_send_calllog_errors():
    stage_id = uuid4()
    decision_id = uuid4()
    gip = _user(UserRole.GIP)
    app = _app(
        gip,
        {
            get_spine_sync_service: lambda: _SyncStub(),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        # sync: 404 при отсутствии этапа (repo.get → None).
        response = await client.post(
            f"/api/release-stages/{stage_id}/sync", json={"contracts": []}
        )
        assert response.status_code == 404

        approved = await client.post(
            f"/api/management-decisions/{decision_id}/approve"
        )
        assert approved.status_code == 200
        assert approved.json()["id"]

        sent = await client.post(
            f"/api/management-decisions/{decision_id}/send"
        )
        assert sent.status_code == 200

        patched = await client.patch(
            f"/api/management-decisions/{decision_id}",
            json={"status": "implemented"},
        )
        assert patched.status_code == 400

        log = await client.get("/api/spine/call-log")
        assert log.status_code == 200

        flushed = await client.post("/api/spine/outbox/flush", json={})
        assert flushed.status_code == 200


@pytest.mark.asyncio(loop_scope="function")
async def test_sync_stage_found_and_bad_request():
    gip = _user(UserRole.GIP)
    stage = SimpleNamespace(id=uuid4())

    class _StageRepo:
        async def get(self, stage_id):
            return stage

    app = _app(
        gip,
        {
            get_release_stage_repo: lambda: _StageRepo(),
            get_spine_sync_service: lambda: _SyncStub(fail_k1=True),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/release-stages/{stage.id}/sync",
            json={"contracts": ["K1"]},
        )
        assert response.status_code == 400


_TOKEN = "super-secret-token"

_FIXED_DETAILS = {
    409: {"конфликт контура спайна", "конфликт реестра внешних идентификаторов"},
    400: {"ошибка контура спайна"},
    403: {"ошибка контура спайна"},
    502: {"ошибка аутентификации в спайне", "ошибка контура спайна"},
    202: {"ошибка контура спайна"},
}


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (SpinePayloadConflictError(f"conflict {_TOKEN}"), 409),
        (ExternalIdLinkConflictError(f"registry {_TOKEN}"), 409),
        (SpinePayloadRejectedError(f"bad payload {_TOKEN}"), 400),
        (SpineScopeError(f"forbidden {_TOKEN}"), 403),
        (SpineAuthError(f"invalid token {_TOKEN}"), 502),
        (SpineError(f"generic {_TOKEN}"), 502),
        (SpineUnavailableError(f"timeout {_TOKEN}"), 202),
    ],
)
async def test_error_responses_never_contain_token(exc, expected):
    """Токен и str(exc) не попадают в тело: detail фиксирован (§6.2)."""
    gip = _user(UserRole.GIP)
    app = _app(
        gip,
        {
            get_release_stage_repo: lambda: _StageRepoStub(),
            get_spine_sync_service: lambda: _RaisingSyncStub(exc),
            get_management_decision_service: lambda: _DecisionStub(),
            get_spine_call_log_repo: lambda: _LogStub(),
            get_spine_outbox_service: lambda: _OutboxStub(),
        },
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync",
            json={"contracts": ["K1"]},
        )
    assert response.status_code == expected, response.text
    body = response.text
    assert _TOKEN not in body
    assert "***" not in body
    assert "Traceback" not in body
    payload = response.json()
    assert payload["detail"] in _FIXED_DETAILS[expected]
    if expected == 202:
        assert payload["status"] == "queued"


