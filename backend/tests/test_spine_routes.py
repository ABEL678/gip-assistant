"""Роут-тесты спайна (5.2, тесты 26–27): auth/роли и коды ответов.

Гвард изоляции здесь **живой** (долг №1, ветка `feat/spine-address-ownership`):
подменяются только актор, сессия и репозитории, которые гвард читает. К1/К2
(`POST /api/release-stages/{stage_id}/sync`) адресацию не меняли — `stage_id`
у них в пути с самого начала, и гвард на них работал и до этой ветки; изменилось
только то, что заглушка больше не маскирует его работу. Доказательство —
пара «свой `stage_id` → 200 / чужой → 404 с телом `NOT_FOUND_DETAIL`»
(`test_sync_stage_isolation_by_stage_id`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL, enforce_ownership
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_management_decision_service,
    get_project_member_repo,
    get_project_repo,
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
    return User(id=uuid4(), name="Test", role=role, organization_id=_ORG)


#: Организация акторов и проектов этих кейсов (G-B07: NULL → отказ).
_ORG = uuid4()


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
    """Этап существует и называет свой проект (гвард читает `project_id`)."""

    def __init__(self, stage=None) -> None:
        self.stage = stage or SimpleNamespace(id=uuid4(), project_id=uuid4())

    async def get(self, stage_id):
        return self.stage

    async def project_id_of(self, stage_id):
        return self.stage.project_id


async def _empty_session():
    """Сессия-заглушка: репозитории и сервисы подменены, БД не нужна."""
    yield None


#: Код проекта в адресе pull-маршрутов (`/api/spine/projects/{code}/pull/…`).
_CODE = "PRJ-1"

#: «Членство в любом проекте» — метка `_MemberRepoStub` для кейсов не про
#: изоляцию (роли, коды ответов). Изоляционные кейсы передают id проекта.
PERMISSIVE_MEMBERSHIP = object()


class _ProjectRepoStub:
    """Проект по коду (адрес) и по id; `get_by_id` всеядный по id.

    Всеядность осознанная: кейсы этого модуля проверяют роли и коды, а не
    отсутствие проекта. Негатив изоляции строится на **членстве**
    (`_MemberRepoStub` с конкретным id), а не на «нет строки проекта».
    """

    def __init__(self, *, project_id=None, code: str = _CODE) -> None:
        self.id = project_id or uuid4()
        self.code = code

    async def get_by_id(self, project_id):
        return SimpleNamespace(
            id=project_id, code=self.code, organization_id=_ORG
        )

    async def get_by_code(self, code):
        if code != self.code:
            return None
        return SimpleNamespace(
            id=self.id, code=self.code, organization_id=_ORG
        )

    async def get_id_by_code(self, code):
        return self.id if code == self.code else None

    async def get_organization_id(self, project_id):
        return _ORG


class _MemberRepoStub:
    """Членство актора: `PERMISSIVE_MEMBERSHIP` — везде, id — только там.

    Ключ по id проекта — предмет проверки: фейк, начавший отдавать членство на
    любой проект (мутация M3), обязан ронять негативные кейсы модуля.
    """

    def __init__(self, scope=PERMISSIVE_MEMBERSHIP) -> None:
        self.scope = scope

    async def get_by_project_and_user(self, project_id, user_id):
        if self.scope is PERMISSIVE_MEMBERSHIP or project_id == self.scope:
            return SimpleNamespace(project_id=project_id, user_id=user_id)
        return None


class _DecisionRepoStub:
    """Репозиторий решений: гвард (ветка `decision_id`) читает `project_id`."""

    def __init__(self, decision=None) -> None:
        self.decision = decision or SimpleNamespace(
            id=uuid4(), project_id=uuid4()
        )

    async def get(self, decision_id):
        return self.decision

    async def get_by_id(self, decision_id):
        return self.decision


class _MissingStageRepo:
    """Этапа нет: `get` → `None` (404 из обработчика, как и до смены)."""

    async def get(self, stage_id):
        return None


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


def _app(
    user: User | None,
    overrides: dict | None = None,
    *,
    member_scope=PERMISSIVE_MEMBERSHIP,
) -> FastAPI:
    """Приложение спайна с **живым** гвардом изоляции.

    Заглушка гварда снята (долг №1): подменяются актор, сессия и
    репозитории, которые гвард читает. `member_scope` — проект, где у актора
    есть членство (по умолчанию — везде: кейсы модуля не про изоляцию).
    """
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[get_project_repo] = lambda: _ProjectRepoStub()
    app.dependency_overrides[get_project_member_repo] = lambda: _MemberRepoStub(
        member_scope
    )
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    for key, value in (overrides or {}).items():
        app.dependency_overrides[key] = value
    app.dependency_overrides.setdefault(
        get_release_stage_repo, lambda: _MissingStageRepo()
    )
    app.dependency_overrides.setdefault(
        deps.get_management_decision_repo, lambda: _DecisionRepoStub()
    )
    register_spine_exception_handlers(app)
    return app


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
            # Этап и решение существуют, членство есть: гвард пропускает
            # запрос, и 403 приходит от **ролевого** гейта, а не от изоляции.
            get_release_stage_repo: lambda: _StageRepoStub(),
            deps.get_management_decision_repo: lambda: _DecisionRepoStub(),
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
        ("post", f"/api/spine/projects/{_CODE}/pull/k3", {"release_stage_id": str(stage_id)}),
        ("post", f"/api/spine/projects/{_CODE}/pull/k4", {"release_stage_id": str(stage_id)}),
        ("post", f"/api/spine/projects/{_CODE}/pull/k5", {"release_stage_id": str(stage_id)}),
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
    # `project_id` читает гвард (ветка `stage_id`): без него этап не resolver'ится.
    stage = SimpleNamespace(id=uuid4(), project_id=uuid4())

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



def test_guard_is_not_stubbed():
    """Мета-тест: гвард изоляции не заглушён (иначе негативы фиктивны)."""
    app = _app(_user(UserRole.GIP))
    assert enforce_ownership not in app.dependency_overrides


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    "member,expected",
    [(True, 200), (False, 404)],
    ids=["own-stage", "foreign-stage"],
)
async def test_sync_stage_isolation_by_stage_id(member, expected):
    """К1/К2: чужой `stage_id` — 404 с телом `NOT_FOUND_DETAIL` от гварда.

    Пара «свой этап → 200 / чужой → 404»: положительный кейс падает, если
    отказа начнут отдавать всем; негативный — если снять резолв владельца
    (мутация M1 из записки реализации). Тело `NOT_FOUND_DETAIL` отличает
    отказ изоляции от прежнего `f"ReleaseStage {id} not found"`: раньше
    отказ гварда был неотличим от «нет объекта», и кейс зеленел по неверной
    причине.
    """
    gip = _user(UserRole.GIP)
    stage = SimpleNamespace(id=uuid4(), project_id=uuid4())
    app = _app(
        gip,
        {
            get_release_stage_repo: lambda: _StageRepoStub(stage),
            get_spine_sync_service: lambda: _SyncStub(),
        },
        member_scope=stage.project_id if member else uuid4(),
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/release-stages/{stage.id}/sync", json={"contracts": ["K1"]}
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
