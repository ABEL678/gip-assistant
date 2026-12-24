"""Тесты сервисной поверхности `/api/agent-gateway/*` (G-B03/G-B04, backend).

Проверяются: отсутствие/битые токены → 401; чужой проект → 404 до сервиса;
agent-log без проекта → 403; отозванный токен/субъект → 401 немедленно;
неверные profile/scope/audience/issuer/роль/членство → отказ; create_rfi в
своём проекте → 201, в чужом → 404; collector пишет durable-журнал и не
принимает сырые аргументы.

Fake-репозитории — `mcp_security_utils`; httpx.AsyncClient + ASGITransport.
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

SECRET = "test-gateway-secret"
ISSUER = "gip-assistant"
AGENT_AUD = "gip-mcp-gateway"
SERVICE_AUD = "gip-backend"
SERVICE_SCOPES = ["gateway:proxy", "audit:write"]


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _mint_service(
    stores,
    *,
    scopes: list[str] | None = None,
    ttl: int = 3600,
    subject: str = "gip-mcp-gateway",
    now: datetime | None = None,
    issuer: str = ISSUER,
    audience: str = SERVICE_AUD,
    revoked: bool = False,
) -> str:
    now = now or _now()
    jti = uuid4()
    effective_scopes = list(scopes if scopes is not None else SERVICE_SCOPES)
    token = issue_service_token(
        SECRET,
        jti=jti,
        subject=subject,
        scopes=effective_scopes,
        ttl_seconds=ttl,
        issuer=issuer,
        audience=audience,
        now=now,
    )
    stores.service_tokens.items[jti] = GatewayServiceToken(
        jti=jti,
        subject=subject,
        scopes=effective_scopes,
        expires_at=now + timedelta(seconds=ttl),
        revoked_at=now if revoked else None,
    )
    return token


def _mint_agent(
    stores,
    subject,
    *,
    scopes: list[str] | None = None,
    ttl: int = 3600,
    now: datetime | None = None,
    issuer: str = ISSUER,
    audience: str = AGENT_AUD,
    profile: str | None = None,
    project_id: UUID | None = None,
    owner_user_id: UUID | None = None,
    store_row: bool = True,
) -> str:
    now = now or _now()
    jti = uuid4()
    effective_scopes = list(scopes if scopes is not None else subject.scopes)
    token = issue_agent_token(
        SECRET,
        subject_id=subject.id,
        project_id=project_id or subject.project_id,
        organization_id=subject.organization_id,
        owner_user_id=owner_user_id or subject.owner_user_id,
        profile=profile or subject.profile,
        scopes=effective_scopes,
        jti=jti,
        ttl_seconds=ttl,
        issuer=issuer,
        audience=audience,
        now=now,
    )
    if store_row:
        stores.agent_tokens.items[jti] = McpAgentToken(
            jti=jti,
            subject_id=subject.id,
            expires_at=now + timedelta(seconds=ttl),
        )
    return token


def _headers(actor, *, agent_token: str | None = None, service_token: str | None = None):
    return {
        "Authorization": f"Bearer {service_token or actor.service_token}",
        "X-Agent-Token": agent_token or actor.agent_token,
    }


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
    def __init__(self) -> None:
        self.saved: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        entry.created_at = datetime.now(UTC)
        self.saved.append(entry)
        return entry


class _Stores:
    def __init__(self) -> None:
        self.subjects = FakeSubjectRepo()
        self.agent_tokens = FakeAgentTokenRepo()
        self.service_tokens = FakeServiceTokenRepo()
        self.tool_calls = FakeToolCallRepo()
        self.projects = FakeProjectRepo()
        self.users = FakeUserRepo()
        self.members = FakeMemberRepo()


@pytest.fixture
def stores() -> _Stores:
    return _Stores()


@pytest.fixture
def actor(stores: _Stores):
    org_id = uuid4()
    project = Project(name="Проект А", code="P-A", organization_id=org_id)
    stores.projects.items[project.id] = project
    owner = User(name="ГИП А", role=UserRole.GIP, is_active=True, organization_id=org_id)
    stores.users.items[owner.id] = owner
    stores.members.items[(project.id, owner.id)] = ProjectMember(
        project_id=project.id,
        user_id=owner.id,
        role_in_project=ProjectMemberRole.GIP,
    )
    subject = make_subject(
        project_id=project.id,
        owner_user_id=owner.id,
        organization_id=org_id,
        name="rfi-agent-a",
    )
    stores.subjects.items[subject.id] = subject
    return SimpleNamespace(
        project=project,
        owner=owner,
        subject=subject,
        org_id=org_id,
        agent_token=_mint_agent(stores, subject),
        service_token=_mint_service(stores),
    )


@pytest.fixture
def other_actor(stores: _Stores):
    org_id = uuid4()
    project = Project(name="Проект Б", code="P-B", organization_id=org_id)
    stores.projects.items[project.id] = project
    owner = User(name="ГИП Б", role=UserRole.GIP, is_active=True, organization_id=org_id)
    stores.users.items[owner.id] = owner
    stores.members.items[(project.id, owner.id)] = ProjectMember(
        project_id=project.id,
        user_id=owner.id,
        role_in_project=ProjectMemberRole.GIP,
    )
    subject = make_subject(
        project_id=project.id,
        owner_user_id=owner.id,
        organization_id=org_id,
        name="rfi-agent-b",
    )
    stores.subjects.items[subject.id] = subject
    return SimpleNamespace(
        project=project,
        owner=owner,
        subject=subject,
        org_id=org_id,
        agent_token=_mint_agent(stores, subject),
        service_token=_mint_service(stores),
    )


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
def gateway_app(stores, rfi_agent_service, rfi_service, log_repo) -> FastAPI:
    app = FastAPI()
    app.include_router(agent_gateway_router)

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
    app.dependency_overrides[get_gateway_service_token_repo] = (
        lambda: stores.service_tokens
    )
    app.dependency_overrides[get_tool_call_log_repo] = lambda: stores.tool_calls
    app.dependency_overrides[get_project_repo] = lambda: stores.projects
    app.dependency_overrides[get_user_repo] = lambda: stores.users
    app.dependency_overrides[get_project_member_repo] = lambda: stores.members
    app.dependency_overrides[get_rfi_agent_service] = lambda: rfi_agent_service
    app.dependency_overrides[get_rfi_service] = lambda: rfi_service
    app.dependency_overrides[get_agent_log_service] = (
        lambda: AgentLogService(repository=log_repo)
    )
    return app


@pytest.fixture
async def client(gateway_app: FastAPI):
    transport = ASGITransport(app=gateway_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    gateway_app.dependency_overrides.clear()


# ---------- 401: нет/битые токены, отзыв, срок ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "url", "payload"),
    [
        ("GET", "/api/agent-gateway/rfis/overdue", None),
        ("GET", "/api/agent-gateway/agent-log", None),
        ("POST", "/api/agent-gateway/rfis", {"title": "x"}),
        ("POST", "/api/agent-gateway/agent-log", {"message": "x"}),
        ("POST", "/api/agent-gateway/tool-calls", {}),
    ],
)
async def test_all_gateway_routes_require_token(client, method, url, payload):
    request_url = f"{url}?project_id={uuid4()}" if "overdue" in url else url
    response = await client.request(method, request_url, json=payload)
    assert response.status_code == 401, f"{method} {url}"


@pytest.mark.asyncio
async def test_overdue_bad_signature_401(client, actor, rfi_agent_service):
    jti = uuid4()
    token = issue_service_token(
        "other-secret", jti=jti, scopes=SERVICE_SCOPES, now=_now()
    )
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, service_token=token),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_disabled_surface_when_secret_empty(
    client, gateway_app, actor, rfi_agent_service
):
    gateway_app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET="",
        GATEWAY_TOKEN_ISSUER=ISSUER,
        GATEWAY_AGENT_AUDIENCE=AGENT_AUD,
        GATEWAY_SERVICE_AUDIENCE=SERVICE_AUD,
    )
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_agent_token_401(client, actor, rfi_agent_service):
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers={"Authorization": f"Bearer {actor.service_token}"},
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoked_agent_token_401_next_request(
    client, stores, actor, rfi_agent_service
):
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 200
    # отзыв в реестре — без перевыпуска и без кэша
    row = next(iter(stores.agent_tokens.items.values()))
    row.revoked_at = datetime.now(UTC)
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 401
    assert rfi_agent_service.list_overdue.await_count == 1


@pytest.mark.asyncio
async def test_revoked_subject_401_next_request(
    client, stores, actor, rfi_agent_service
):
    mark_revoked(stores.subjects.items[actor.subject.id])
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_agent_token_401(client, stores, actor, rfi_agent_service):
    expired = _mint_agent(stores, actor.subject, ttl=60, now=_now() - timedelta(hours=1))
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, agent_token=expired),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoked_service_token_401(client, stores, actor, rfi_agent_service):
    token = _mint_service(stores, revoked=True)
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, service_token=token),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_agent_token_cannot_be_service_token(client, actor, rfi_agent_service):
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, service_token=actor.agent_token),
    )
    assert response.status_code == 401
    rfi_agent_service.list_overdue.assert_not_awaited()


# ---------- 401/403: audience/issuer/profile/scope/членство ----------


@pytest.mark.asyncio
async def test_wrong_audience_agent_token_401(client, stores, actor, rfi_agent_service):
    token = _mint_agent(stores, actor.subject, audience="other-audience")
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, agent_token=token),
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_wrong_issuer_agent_token_401(client, stores, actor, rfi_agent_service):
    token = _mint_agent(stores, actor.subject, issuer="evil-issuer")
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, agent_token=token),
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_wrong_audience_service_token_401(client, stores, actor, rfi_agent_service):
    token = _mint_service(stores, audience="other-service-aud")
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, service_token=token),
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_service_token_without_proxy_scope_403(client, stores, actor, rfi_agent_service):
    token = _mint_service(stores, scopes=["audit:write"])
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, service_token=token),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "scope required: gateway:proxy"


@pytest.mark.asyncio
async def test_create_rfi_without_write_scope_403(client, stores, actor, rfi_service):
    token = _mint_agent(stores, actor.subject, scopes=["rfi:read"])
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor, agent_token=token),
        json={"project_id": str(actor.project.id), "title": "Нельзя"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "scope required: rfi:write"
    rfi_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_overdue_without_read_scope_403(client, stores, actor, rfi_agent_service):
    token = _mint_agent(stores, actor.subject, scopes=["agentlog:read"])
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, agent_token=token),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "scope required: rfi:read"
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_wrong_profile_403(client, stores, actor, rfi_agent_service):
    actor.subject.profile = "other_profile"
    token = _mint_agent(stores, actor.subject, profile="other_profile")
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor, agent_token=token),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "profile not allowed"
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_owner_without_membership_403(client, stores, actor, rfi_agent_service):
    stores.members.items.clear()
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "project membership required"
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_owner_observer_cannot_create_rfi_403(
    client, stores, actor, rfi_service
):
    actor.owner.role = UserRole.OBSERVER
    stores.members.items[(actor.project.id, actor.owner.id)].role_in_project = (
        ProjectMemberRole.OBSERVER
    )
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor),
        json={"project_id": str(actor.project.id), "title": "Нельзя"},
    )
    assert response.status_code == 403
    rfi_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_observer_membership_with_gip_role_cannot_mutate_403(
    client, stores, actor, rfi_service
):
    stores.members.items[(actor.project.id, actor.owner.id)].role_in_project = (
        ProjectMemberRole.OBSERVER
    )
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor),
        json={"project_id": str(actor.project.id), "title": "Нельзя"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "project role cannot mutate"
    rfi_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_organization_mismatch_403(client, stores, actor, rfi_agent_service):
    actor.project.organization_id = uuid4()
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "organization mismatch"


# ---------- cross-project и agent-log без проекта ----------


@pytest.mark.asyncio
async def test_foreign_project_overdue_404_before_service(
    client, actor, other_actor, rfi_agent_service
):
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={other_actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 404
    rfi_agent_service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_foreign_project_create_rfi_404_before_service(
    client, actor, other_actor, rfi_service
):
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor),
        json={"project_id": str(other_actor.project.id), "title": "Чужой"},
    )
    assert response.status_code == 404
    rfi_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_agent_log_without_project_403(client, actor, rfi_agent_service):
    response = await client.get(
        "/api/agent-gateway/agent-log",
        headers=_headers(actor),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "project_id required"
    rfi_agent_service.list_log.assert_not_awaited()


@pytest.mark.asyncio
async def test_notify_without_project_403(client, actor, log_repo):
    response = await client.post(
        "/api/agent-gateway/agent-log",
        headers=_headers(actor),
        json={"message": "без проекта"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "project_id required"
    assert log_repo.saved == []


@pytest.mark.asyncio
async def test_foreign_project_agent_log_404(
    client, actor, other_actor, rfi_agent_service
):
    response = await client.get(
        f"/api/agent-gateway/agent-log?project_id={other_actor.project.id}",
        headers=_headers(actor),
    )
    assert response.status_code == 404
    rfi_agent_service.list_log.assert_not_awaited()


# ---------- успешные сценарии ----------


@pytest.mark.asyncio
async def test_overdue_with_bound_project_200(client, actor, rfi_agent_service):
    rfi_agent_service.list_overdue.return_value = [_make_rfi(actor.project.id)]
    response = await client.get(
        f"/api/agent-gateway/rfis/overdue?project_id={actor.project.id}",
        headers=_headers(actor),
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
    rfi_agent_service.list_overdue.assert_awaited_once_with(actor.project.id)


@pytest.mark.asyncio
async def test_agent_log_with_bound_project_200(client, actor, rfi_agent_service):
    rfi_agent_service.list_log.return_value = [
        AgentLogEntry(
            action="notify",
            agent_name="rfi_agent",
            project_id=actor.project.id,
            result="success",
            created_at=datetime.now(UTC),
        )
    ]
    response = await client.get(
        f"/api/agent-gateway/agent-log?project_id={actor.project.id}&limit=5",
        headers=_headers(actor),
    )
    assert response.status_code == 200, response.text
    assert response.json()[0]["action"] == "notify"
    rfi_agent_service.list_log.assert_awaited_once_with(
        project_id=actor.project.id, limit=5
    )


@pytest.mark.asyncio
async def test_create_rfi_in_bound_project_201(client, actor, rfi_service):
    rfi_service.create.return_value = _make_rfi(actor.project.id)
    decision_id = uuid4()
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor),
        json={
            "project_id": str(actor.project.id),
            "title": "RFI от агента",
            "rfi_cause_decision_id": str(decision_id),
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["project_id"] == str(actor.project.id)
    assert body["title"] == "RFI от агента"
    rfi_service.create.assert_awaited_once_with(
        project_id=actor.project.id,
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
async def test_notify_in_bound_project_201(client, actor, log_repo):
    entity_id = uuid4()
    response = await client.post(
        "/api/agent-gateway/agent-log",
        headers=_headers(actor),
        json={
            "project_id": str(actor.project.id),
            "entity_type": "rfi",
            "entity_id": str(entity_id),
            "message": "RFI просрочен",
        },
    )
    assert response.status_code == 201, response.text
    assert len(log_repo.saved) == 1
    entry = log_repo.saved[0]
    assert entry.project_id == actor.project.id
    assert entry.action == "notify"
    assert entry.evidence == {"message": "RFI просрочен"}


# ---------- create_rfi: агент создаёт только open (MAJOR-1) ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state", ["escalated", "closed", "answered", "registered", "sent"]
)
async def test_create_rfi_privileged_state_422(
    client, actor, rfi_service, state
):
    """Привилегированное/терминальное состояние от агента — 422 до сервиса.

    Ни создания RFI, ни эскалации, ни записи confirm не происходит.
    """
    response = await client.post(
        "/api/agent-gateway/rfis",
        headers=_headers(actor),
        json={
            "project_id": str(actor.project.id),
            "title": "Эскалировать в обход confirm",
            "rfi_state": state,
        },
    )

    assert response.status_code == 422, response.text
    detail = response.text
    assert "open" in detail
    rfi_service.create.assert_not_awaited()
    rfi_service.escalate.assert_not_awaited()
    rfi_service.escalate_manual.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra", [{}, {"rfi_state": None}, {"rfi_state": "open"}]
)
async def test_create_rfi_open_state_always_forces_open(
    client, actor, rfi_service, extra
):
    """Отсутствует/None/open → сервис получает ровно RfiState.OPEN."""
    rfi_service.create.return_value = _make_rfi(actor.project.id)
    body = {
        "project_id": str(actor.project.id),
        "title": "RFI от агента",
        "rfi_cause_decision_id": str(uuid4()),
        **extra,
    }

    response = await client.post(
        "/api/agent-gateway/rfis", headers=_headers(actor), json=body
    )

    assert response.status_code == 201, response.text
    rfi_service.create.assert_awaited_once()
    assert rfi_service.create.call_args.kwargs["rfi_state"] == RfiState.OPEN
