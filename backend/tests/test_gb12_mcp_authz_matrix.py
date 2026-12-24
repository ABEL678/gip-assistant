"""G-B12 · трассируемая матрица G-B03/G-B04: service JWT, scope, проект/org, отзыв.

Явные ``parametrize``-матрицы по всем четырём data-роутам
``/api/agent-gateway/*`` (overdue, agent-log GET, create_rfi, agent-log POST):

* G-B03-scope — нет требуемого scope → 403 ``scope required: <scope>`` до
  сервиса; scope есть → 2xx и вызов сервиса;
* G-B03-service-jwt — нет service-JWT / agent-JWT вместо service /
  нет agent-токена / нет ``gateway:proxy`` / service отозван → 401/403;
* G-B03-project-org — чужой проект → 404, чужая организация → 403 до сервиса;
* G-B03-revocation — отзыв agent-токена, субъекта или service-токена
  действует со следующего же запроса → 401 до сервиса;
* G-B03-registry — подписанный agent-токен с чужим ``project_id``-клеймом
  (не совпадает с реестром субъекта) → 401;
* G-B04-collector — collector принимает только service-JWT (agent-JWT в
  ``Authorization`` → 401), запись не создаётся.

Fake-репозитории — ``mcp_security_utils``; httpx.AsyncClient + ASGITransport.
Существующие ``test_agent_gateway_routes.py`` / ``test_gateway_collector_routes.py``
не дублируются точечно — матрица делает покрытие явным и расширяет его на
agent-log GET/POST и POST-отзыв.
"""

from datetime import UTC, date, datetime, timedelta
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
    get_project_member_repo,
    get_project_repo,
    get_rfi_agent_service,
    get_rfi_service,
    get_user_repo,
)
from backend.src.adapters.api.gateway_auth import (
    get_gateway_service_token_repo,
    get_mcp_agent_token_repo,
    get_mcp_subject_repo,
    get_tool_call_log_repo,
)
from backend.src.adapters.api.routes.agent_gateway import (
    router as agent_gateway_router,
)
from backend.src.adapters.security.gateway_token import (
    issue_agent_token,
    issue_service_token,
)
from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.mcp_security import (
    GatewayServiceToken,
    McpAgentToken,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.agent_log_service import AgentLogService
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RfiState,
    UserRole,
)
from backend.tests.mcp_security_utils import (
    FakeAgentTokenRepo,
    FakeMemberRepo,
    FakeProjectRepo,
    FakeServiceTokenRepo,
    FakeSubjectRepo,
    FakeToolCallRepo,
    FakeUserRepo,
    make_subject,
    mark_revoked,
)

SECRET = "gb12-gateway-secret"
ISSUER = "gip-assistant"
AGENT_AUD = "gip-mcp-gateway"
SERVICE_AUD = "gip-backend"
ALL_SCOPES = ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"]

_ROUTES = [
    pytest.param("GET", "/api/agent-gateway/rfis/overdue", "overdue", "rfi:read", "rfi:read", id="G-B03-route-overdue"),
    pytest.param("GET", "/api/agent-gateway/agent-log", "agent_log_read", "agentlog:read", "agentlog:read", id="G-B03-route-agent-log-read"),
    pytest.param("POST", "/api/agent-gateway/rfis", "create_rfi", "rfi:write", "rfi:write", id="G-B03-route-create-rfi"),
    pytest.param("POST", "/api/agent-gateway/agent-log", "notify", "agentlog:write", "agentlog:write", id="G-B03-route-agent-log-write"),
]


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class _FakeAgentLogRepo:
    def __init__(self) -> None:
        self.saved: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        entry.created_at = datetime.now(UTC)
        self.saved.append(entry)
        return entry


def _mint_service(stores, *, scopes=None, revoked=False) -> tuple[str, UUID]:
    now = _now()
    jti = uuid4()
    effective = list(scopes if scopes is not None else ["gateway:proxy", "audit:write"])
    token = issue_service_token(
        SECRET,
        jti=jti,
        subject="gip-mcp-gateway",
        scopes=effective,
        ttl_seconds=3600,
        issuer=ISSUER,
        audience=SERVICE_AUD,
        now=now,
    )
    stores.service_tokens.items[jti] = GatewayServiceToken(
        jti=jti,
        subject="gip-mcp-gateway",
        scopes=effective,
        expires_at=now + timedelta(seconds=3600),
        revoked_at=now if revoked else None,
    )
    return token, jti


def _mint_agent(stores, subject, *, scopes=None, project_id=None) -> tuple[str, UUID]:
    now = _now()
    jti = uuid4()
    effective = list(scopes if scopes is not None else subject.scopes)
    token = issue_agent_token(
        SECRET,
        subject_id=subject.id,
        project_id=project_id or subject.project_id,
        organization_id=subject.organization_id,
        owner_user_id=subject.owner_user_id,
        profile=subject.profile,
        scopes=effective,
        jti=jti,
        ttl_seconds=3600,
        issuer=ISSUER,
        audience=AGENT_AUD,
        now=now,
    )
    stores.agent_tokens.items[jti] = McpAgentToken(
        jti=jti, subject_id=subject.id, expires_at=now + timedelta(seconds=3600)
    )
    return token, jti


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


def _seed_actor(stores, *, suffix: str, org_id: UUID | None = None):
    org = org_id or uuid4()
    project = Project(name=f"Проект {suffix}", code=f"GB12-{suffix}", organization_id=org)
    stores.projects.items[project.id] = project
    owner = User(name=f"ГИП {suffix}", role=UserRole.GIP, is_active=True, organization_id=org)
    stores.users.items[owner.id] = owner
    stores.members.items[(project.id, owner.id)] = ProjectMember(
        project_id=project.id, user_id=owner.id, role_in_project=ProjectMemberRole.GIP
    )
    subject = make_subject(
        project_id=project.id, owner_user_id=owner.id, organization_id=org, name=f"gb12-agent-{suffix}"
    )
    stores.subjects.items[subject.id] = subject
    agent_token, agent_jti = _mint_agent(stores, subject)
    service_token, service_jti = _mint_service(stores)
    return SimpleNamespace(
        project=project,
        owner=owner,
        subject=subject,
        org_id=org,
        agent_token=agent_token,
        agent_jti=agent_jti,
        service_token=service_token,
        service_jti=service_jti,
    )


@pytest.fixture
def world() -> SimpleNamespace:
    stores = SimpleNamespace(
        subjects=FakeSubjectRepo(),
        agent_tokens=FakeAgentTokenRepo(),
        service_tokens=FakeServiceTokenRepo(),
        tool_calls=FakeToolCallRepo(),
        projects=FakeProjectRepo(),
        users=FakeUserRepo(),
        members=FakeMemberRepo(),
    )
    actor = _seed_actor(stores, suffix="A")
    other = _seed_actor(stores, suffix="B")
    rfi_agent_service = AsyncMock()
    rfi_agent_service.list_overdue = AsyncMock(return_value=[])
    rfi_agent_service.list_log = AsyncMock(return_value=[])
    rfi_service = AsyncMock()
    log_repo = _FakeAgentLogRepo()
    return SimpleNamespace(
        stores=stores,
        actor=actor,
        other=other,
        project=actor.project,
        foreign_project=other.project,
        subject=actor.subject,
        agent_token=actor.agent_token,
        service_token=actor.service_token,
        rfi_agent_service=rfi_agent_service,
        rfi_service=rfi_service,
        log_repo=log_repo,
    )


@pytest.fixture
def gateway_app(world: SimpleNamespace) -> FastAPI:
    app = FastAPI()
    app.include_router(agent_gateway_router)
    stores = world.stores

    async def _empty_session():
        yield None

    app.dependency_overrides[get_db_session] = _empty_session
    app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET,
        GATEWAY_TOKEN_ISSUER=ISSUER,
        GATEWAY_AGENT_AUDIENCE=AGENT_AUD,
        GATEWAY_SERVICE_AUDIENCE=SERVICE_AUD,
    )
    app.dependency_overrides[get_mcp_subject_repo] = lambda: stores.subjects
    app.dependency_overrides[get_mcp_agent_token_repo] = lambda: stores.agent_tokens
    app.dependency_overrides[get_gateway_service_token_repo] = lambda: stores.service_tokens
    app.dependency_overrides[get_tool_call_log_repo] = lambda: stores.tool_calls
    app.dependency_overrides[get_project_repo] = lambda: stores.projects
    app.dependency_overrides[get_user_repo] = lambda: stores.users
    app.dependency_overrides[get_project_member_repo] = lambda: stores.members
    app.dependency_overrides[get_rfi_agent_service] = lambda: world.rfi_agent_service
    app.dependency_overrides[get_rfi_service] = lambda: world.rfi_service
    app.dependency_overrides[get_agent_log_service] = lambda: AgentLogService(
        repository=world.log_repo
    )
    return app


@pytest.fixture
async def client(gateway_app: FastAPI):
    async with AsyncClient(
        transport=ASGITransport(app=gateway_app), base_url="http://test"
    ) as c:
        yield c
    gateway_app.dependency_overrides.clear()


def _headers(world: SimpleNamespace, *, agent=True, service=True, agent_token=None, service_token=None):
    headers = {}
    if service:
        headers["Authorization"] = f"Bearer {service_token or world.service_token}"
    if agent:
        headers["X-Agent-Token"] = agent_token or world.agent_token
    return headers


async def _send(client, world, method, path, kind, project_id, headers=None):
    headers = _headers(world) if headers is None else headers
    payload = None
    url = path
    if method == "GET":
        url = f"{path}?project_id={project_id}"
    elif kind == "create_rfi":
        payload = {"project_id": str(project_id), "title": "RFI G-B12"}
    else:
        payload = {"project_id": str(project_id), "message": "Уведомление G-B12"}
    return await client.request(method, url, headers=headers, json=payload)


def _configure_success(world: SimpleNamespace, kind: str, project_id: UUID) -> None:
    if kind == "overdue":
        world.rfi_agent_service.list_overdue.return_value = [_make_rfi(project_id)]
    elif kind == "agent_log_read":
        world.rfi_agent_service.list_log.return_value = [
            AgentLogEntry(
                action="notify",
                agent_name="rfi_agent",
                project_id=project_id,
                result="success",
                created_at=datetime.now(UTC),
            )
        ]
    elif kind == "create_rfi":
        world.rfi_service.create.return_value = _make_rfi(project_id)


def _assert_service_not_called(world: SimpleNamespace, kind: str) -> None:
    if kind == "overdue":
        world.rfi_agent_service.list_overdue.assert_not_awaited()
    elif kind == "agent_log_read":
        world.rfi_agent_service.list_log.assert_not_awaited()
    elif kind == "create_rfi":
        world.rfi_service.create.assert_not_awaited()
    else:
        assert world.log_repo.saved == []


def _assert_service_called(world: SimpleNamespace, kind: str) -> None:
    if kind == "overdue":
        world.rfi_agent_service.list_overdue.assert_awaited_once()
    elif kind == "agent_log_read":
        world.rfi_agent_service.list_log.assert_awaited_once()
    elif kind == "create_rfi":
        world.rfi_service.create.assert_awaited_once()
    else:
        assert len(world.log_repo.saved) == 1


# ---------- G-B03-scope ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,kind,scope_param,required_scope", _ROUTES)
async def test_gb03_scope_missing_403_before_service(
    client, world, method, path, kind, scope_param, required_scope
):
    _configure_success(world, kind, world.project.id)
    token, _ = _mint_agent(
        world.stores,
        world.subject,
        scopes=[s for s in ALL_SCOPES if s != required_scope],
    )
    response = await _send(
        client, world, method, path, kind, world.project.id,
        headers=_headers(world, agent_token=token),
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == f"scope required: {required_scope}"
    _assert_service_not_called(world, kind)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,kind,scope_param,required_scope", _ROUTES)
async def test_gb03_scope_present_positive_2xx(
    client, world, method, path, kind, scope_param, required_scope
):
    _configure_success(world, kind, world.project.id)
    response = await _send(client, world, method, path, kind, world.project.id)
    assert response.status_code in (200, 201), response.text
    _assert_service_called(world, kind)


# ---------- G-B03-service-jwt ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,kind,scope_param,required_scope", _ROUTES)
@pytest.mark.parametrize("variant", ["no_authorization", "agent_jwt_as_service", "missing_agent_token", "missing_proxy_scope", "revoked_service"])
async def test_gb03_service_jwt_matrix(
    client, world, method, path, kind, scope_param, required_scope, variant
):
    _configure_success(world, kind, world.project.id)
    expected_status = 401
    if variant == "no_authorization":
        headers = _headers(world, service=False)
    elif variant == "agent_jwt_as_service":
        headers = {
            "Authorization": f"Bearer {world.agent_token}",
            "X-Agent-Token": world.agent_token,
        }
    elif variant == "missing_agent_token":
        headers = _headers(world, agent=False)
    elif variant == "missing_proxy_scope":
        token, _ = _mint_service(world.stores, scopes=["audit:write"])
        headers = _headers(world, service_token=token)
        expected_status = 403
    else:
        token, _ = _mint_service(world.stores, revoked=True)
        headers = _headers(world, service_token=token)

    response = await _send(
        client, world, method, path, kind, world.project.id, headers=headers
    )
    assert response.status_code == expected_status, response.text
    if variant == "missing_proxy_scope":
        assert response.json()["detail"] == "scope required: gateway:proxy"
    _assert_service_not_called(world, kind)


# ---------- G-B03-project-org ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,kind,scope_param,required_scope", _ROUTES)
@pytest.mark.parametrize("violation", ["foreign_project", "org_mismatch"])
async def test_gb03_cross_project_and_org_denied_before_service(
    client, world, method, path, kind, scope_param, required_scope, violation
):
    if violation == "foreign_project":
        target = world.foreign_project.id
    else:
        target = world.project.id
        world.project.organization_id = uuid4()  # субъект/владелец — в прежней org
    response = await _send(client, world, method, path, kind, target)
    if violation == "foreign_project":
        assert response.status_code == 404, response.text
    else:
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == "organization mismatch"
    _assert_service_not_called(world, kind)


# ---------- G-B03-revocation ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,kind,scope_param,required_scope", _ROUTES)
@pytest.mark.parametrize("revocation", ["agent_token", "subject", "service_token"])
async def test_gb03_revocation_matrix_next_request_401(
    client, world, method, path, kind, scope_param, required_scope, revocation
):
    _configure_success(world, kind, world.project.id)
    stores = world.stores
    if revocation == "agent_token":
        stores.agent_tokens.items[world.actor.agent_jti].revoked_at = datetime.now(UTC)
    elif revocation == "subject":
        mark_revoked(world.subject)
    else:
        stores.service_tokens.items[world.actor.service_jti].revoked_at = datetime.now(UTC)
    response = await _send(client, world, method, path, kind, world.project.id)
    assert response.status_code == 401, response.text
    _assert_service_not_called(world, kind)


@pytest.mark.asyncio
async def test_gb03_signed_agent_token_with_foreign_project_claim_rejected_401(
    client, world
):
    """Клейм project_id подписан верно, но не совпадает с реестром субъекта."""
    token, _ = _mint_agent(world.stores, world.subject, project_id=world.foreign_project.id)
    response = await _send(
        client, world, "GET", "/api/agent-gateway/rfis/overdue", "overdue", world.project.id,
        headers=_headers(world, agent_token=token),
    )
    assert response.status_code == 401, response.text
    world.rfi_agent_service.list_overdue.assert_not_awaited()


# ---------- G-B04-collector ----------


def _tool_call_payload(world: SimpleNamespace) -> dict:
    return {
        "request_id": "gb12-req-1",
        "correlation_id": "gb12-req-1",
        "subject_id": str(world.subject.id),
        "subject_name": world.subject.name,
        "token_jti": str(world.actor.agent_jti),
        "project_id": str(world.project.id),
        "profile": "agent_rfi",
        "tool": "create_rfi",
        "scopes": ALL_SCOPES,
        "required_scope": "rfi:write",
        "decision": "allowed",
        "status": "success",
        "duration_ms": 12,
        "argument_bytes": 120,
        "argument_hash": "a" * 64,
        "argument_summary": {"title": {"type": "str", "length": 5, "sha256": "b" * 64}},
        "error_code": None,
        "reason": None,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "variant", ["agent_jwt_as_service", "no_token"], ids=["G-B04-collector-agent-jwt", "G-B04-collector-no-token"]
)
async def test_gb04_collector_accepts_only_service_jwt(client, world, variant):
    headers = (
        {"Authorization": f"Bearer {world.agent_token}"}
        if variant == "agent_jwt_as_service"
        else {}
    )
    response = await client.post(
        "/api/agent-gateway/tool-calls", headers=headers, json=_tool_call_payload(world)
    )
    assert response.status_code == 401, response.text
    assert world.stores.tool_calls.entries == []


@pytest.mark.asyncio
async def test_gb04_collector_positive_service_jwt_writes_journal(client, world):
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {world.service_token}"},
        json=_tool_call_payload(world),
    )
    assert response.status_code == 201, response.text
    assert len(world.stores.tool_calls.entries) == 1
    entry = world.stores.tool_calls.entries[0]
    assert entry.tool == "create_rfi"
    assert str(entry.subject_id) == str(world.subject.id)
    assert entry.project_id == world.project.id
