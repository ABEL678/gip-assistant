"""G-B12 · G-B04: живой путь gateway → backend collector → tool_call_logs без ПД.

Gateway (MCP-сервер с реальными обёртками Tool) и backend (реальный роутер
`/api/agent-gateway/*` с fake-репозиториями) собраны через ASGITransport и
httpx.MockTransport: без сети и без реальной БД.

Матрица:
* ``G-B04-journal-read_rfi_remarks`` / ``-create_rfi`` / ``-send_notification`` —
  успешный вызов каждого из трёх Tool → ровно одна durable-запись
  collector'а: субъект, проект, jti, scope, статус success; чувствительные
  аргументы (title/message с ПД) не попадают в журнал ни в каком виде;
* ``G-B04-journal-unknown-tool`` — неизвестный Tool перехватывается до SDK и
  доходит до backend-collector как denied/unknown_tool; аргументы с ПД не
  логируются.

Дополняет точечные ``test_gateway_mcp_security.py`` (MockTransport gateway) и
``test_mcp_gateway_backend_integration.py`` (create_rfi/revoke) сквозной
матрицей по всем трём Tool и неизвестному Tool.
"""

import dataclasses
import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from gip_mcp_gateway import profiles
from gip_mcp_gateway.auth import bind_agent, verify_agent_token
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.mcp_server import build_mcp_server, quota_limiter
from gip_mcp_gateway.settings import settings
from httpx import ASGITransport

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
from backend.src.adapters.api.routes.agent_gateway import router as backend_router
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
from backend.src.domain.value_objects.mcp_security import (
    ToolCallDecision,
    ToolCallStatus,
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
)

SECRET = "gb12-journal-gateway-secret"
ISSUER = "gip-assistant"
AGENT_AUD = "gip-mcp-gateway"
SERVICE_AUD = "gip-backend"
ALL_SCOPES = ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"]
PII_TITLE = "GB12-СЕКРЕТ: Иванов Иван Иванович, паспорт 45 08 123456"
PII_PARTS = ("GB12-СЕКРЕТ", "Иванов", "паспорт")
UNKNOWN_TOOL = "drop_everything"


class _FakeAgentLogRepo:
    def __init__(self) -> None:
        self.saved: list[AgentLogEntry] = []

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        entry.created_at = datetime.now(UTC)
        self.saved.append(entry)
        return entry


def _row_text(row) -> str:
    return json.dumps(dataclasses.asdict(row), ensure_ascii=False, default=str)


@pytest.fixture
async def stack(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    quota_limiter.reset()
    now = datetime.now(UTC).replace(microsecond=0)

    stores = SimpleNamespace(
        subjects=FakeSubjectRepo(),
        agent_tokens=FakeAgentTokenRepo(),
        service_tokens=FakeServiceTokenRepo(),
        tool_calls=FakeToolCallRepo(),
        projects=FakeProjectRepo(),
        users=FakeUserRepo(),
        members=FakeMemberRepo(),
    )
    org_id = uuid4()
    project = Project(name="Проект G-B12", code="GB12-J", organization_id=org_id)
    stores.projects.items[project.id] = project
    owner = User(name="ГИП G-B12", role=UserRole.GIP, is_active=True, organization_id=org_id)
    stores.users.items[owner.id] = owner
    stores.members.items[(project.id, owner.id)] = ProjectMember(
        project_id=project.id, user_id=owner.id, role_in_project=ProjectMemberRole.GIP
    )
    subject = make_subject(
        project_id=project.id, owner_user_id=owner.id, organization_id=org_id, name="gb12-journal-agent"
    )
    stores.subjects.items[subject.id] = subject

    agent_jti = uuid4()
    agent_token = issue_agent_token(
        SECRET,
        subject_id=subject.id,
        project_id=subject.project_id,
        organization_id=subject.organization_id,
        owner_user_id=subject.owner_user_id,
        profile=subject.profile,
        scopes=subject.scopes,
        jti=agent_jti,
        ttl_seconds=3600,
        issuer=ISSUER,
        audience=AGENT_AUD,
        now=now,
    )
    stores.agent_tokens.items[agent_jti] = McpAgentToken(
        jti=agent_jti, subject_id=subject.id, expires_at=now + timedelta(seconds=3600)
    )
    service_jti = uuid4()
    service_token = issue_service_token(
        SECRET,
        jti=service_jti,
        scopes=["gateway:proxy", "audit:write"],
        ttl_seconds=3600,
        issuer=ISSUER,
        audience=SERVICE_AUD,
        now=now,
    )
    stores.service_tokens.items[service_jti] = GatewayServiceToken(
        jti=service_jti,
        scopes=["gateway:proxy", "audit:write"],
        expires_at=now + timedelta(seconds=3600),
    )

    rfi_service = AsyncMock()
    rfi_service.create.return_value = Task(
        id=uuid4(),
        project_id=project.id,
        title=PII_TITLE,
        rfi_cause_decision_id=uuid4(),
        rfi_cause_goal_id=None,
        rfi_due_date=date(2026, 12, 31),
        rfi_state=RfiState.OPEN,
        deadline=None,
        assignee_id=None,
        is_complex=False,
        is_rfi=True,
        created_at=now,
        updated_at=now,
    )
    rfi_agent_service = AsyncMock()
    rfi_agent_service.list_overdue = AsyncMock(return_value=[])
    rfi_agent_service.list_log = AsyncMock(return_value=[])
    log_repo = _FakeAgentLogRepo()

    backend_app = FastAPI()
    backend_app.include_router(backend_router)

    async def _empty_session():
        yield None

    backend_app.dependency_overrides[get_db_session] = _empty_session
    backend_app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET,
        GATEWAY_TOKEN_ISSUER=ISSUER,
        GATEWAY_AGENT_AUDIENCE=AGENT_AUD,
        GATEWAY_SERVICE_AUDIENCE=SERVICE_AUD,
    )
    backend_app.dependency_overrides[get_mcp_subject_repo] = lambda: stores.subjects
    backend_app.dependency_overrides[get_mcp_agent_token_repo] = lambda: stores.agent_tokens
    backend_app.dependency_overrides[get_gateway_service_token_repo] = lambda: stores.service_tokens
    backend_app.dependency_overrides[get_tool_call_log_repo] = lambda: stores.tool_calls
    backend_app.dependency_overrides[get_project_repo] = lambda: stores.projects
    backend_app.dependency_overrides[get_user_repo] = lambda: stores.users
    backend_app.dependency_overrides[get_project_member_repo] = lambda: stores.members
    backend_app.dependency_overrides[get_rfi_service] = lambda: rfi_service
    backend_app.dependency_overrides[get_rfi_agent_service] = lambda: rfi_agent_service
    backend_app.dependency_overrides[get_agent_log_service] = lambda: AgentLogService(
        repository=log_repo
    )

    principal = verify_agent_token(agent_token, SECRET, issuer=ISSUER, audience=AGENT_AUD)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=backend_app), base_url="http://backend"
    ) as http_client:
        gateway_client = BackendClient(
            base_url="http://backend", service_token=service_token, client=http_client
        )
        server = build_mcp_server(client=gateway_client)
        yield SimpleNamespace(
            stores=stores,
            project=project,
            subject=subject,
            agent_jti=agent_jti,
            agent_token=agent_token,
            service_token=service_token,
            principal=principal,
            server=server,
            rfi_service=rfi_service,
            rfi_agent_service=rfi_agent_service,
            log_repo=log_repo,
        )
    backend_app.dependency_overrides.clear()


def _args_for(tool: str, stack) -> dict:
    if tool == profiles.TOOL_READ_RFI_REMARKS:
        return {"project_id": str(stack.project.id), "include_log": True}
    if tool == profiles.TOOL_CREATE_RFI:
        return {"project_id": str(stack.project.id), "title": PII_TITLE}
    return {"project_id": str(stack.project.id), "message": PII_TITLE}


def _assert_no_pii_in_row(row, stack) -> None:
    text = _row_text(row)
    for marker in PII_PARTS:
        assert marker not in text
    assert stack.agent_token not in text
    assert stack.service_token not in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,expected_scope,sensitive_field",
    [
        pytest.param(
            profiles.TOOL_READ_RFI_REMARKS,
            "rfi:read,agentlog:read",
            None,
            id="G-B04-journal-read_rfi_remarks",
        ),
        pytest.param(
            profiles.TOOL_CREATE_RFI,
            "rfi:write",
            "title",
            id="G-B04-journal-create_rfi",
        ),
        pytest.param(
            profiles.TOOL_SEND_NOTIFICATION,
            "agentlog:write",
            "message",
            id="G-B04-journal-send_notification",
        ),
    ],
)
async def test_gb04_tool_success_durable_journal_without_pii(
    stack, tool, expected_scope, sensitive_field
):
    args = _args_for(tool, stack)
    with bind_agent(stack.principal, stack.agent_token):
        await stack.server.call_tool(tool, args)

    assert len(stack.stores.tool_calls.entries) == 1
    row = stack.stores.tool_calls.entries[0]
    assert row.tool == tool
    assert row.decision is ToolCallDecision.ALLOWED
    assert row.status is ToolCallStatus.SUCCESS
    assert row.subject_id == stack.subject.id
    assert row.token_jti == stack.agent_jti
    assert row.project_id == stack.project.id
    assert row.profile == "agent_rfi"
    assert row.required_scope == expected_scope
    assert row.error_code is None
    assert row.reason is None
    assert row.argument_hash and len(row.argument_hash) == 64
    assert row.argument_bytes > 0
    assert row.request_id and row.correlation_id == row.request_id

    summary = row.argument_summary or {}
    for item in summary.values():
        assert set(item) <= {"type", "length", "sha256"}
    if sensitive_field is not None:
        assert sensitive_field in summary
        assert "length" in summary[sensitive_field]
        assert "sha256" in summary[sensitive_field]
        assert "value" not in summary[sensitive_field]
    _assert_no_pii_in_row(row, stack)
    # Бизнес-слой получил реальные данные, но журнал — только метаданные.
    if tool == profiles.TOOL_CREATE_RFI:
        assert stack.rfi_service.create.await_count == 1
        assert stack.rfi_service.create.call_args.kwargs["title"] == PII_TITLE
    if tool == profiles.TOOL_SEND_NOTIFICATION:
        assert len(stack.log_repo.saved) == 1
        assert stack.log_repo.saved[0].evidence == {"message": PII_TITLE}
    if tool == profiles.TOOL_READ_RFI_REMARKS:
        assert stack.rfi_agent_service.list_log.await_count == 1


@pytest.mark.asyncio
async def test_gb04_unknown_tool_reaches_backend_collector_durable(stack):
    with bind_agent(stack.principal, stack.agent_token):
        with pytest.raises(profiles.UnknownToolError):
            await stack.server.call_tool(
                UNKNOWN_TOOL,
                {"project_id": str(stack.project.id), "title": PII_TITLE, "message": PII_TITLE},
            )

    assert stack.rfi_service.create.await_count == 0
    assert stack.rfi_agent_service.list_overdue.await_count == 0
    assert stack.log_repo.saved == []
    assert len(stack.stores.tool_calls.entries) == 1
    row = stack.stores.tool_calls.entries[0]
    assert row.tool == UNKNOWN_TOOL
    assert row.decision is ToolCallDecision.DENIED
    assert row.status is ToolCallStatus.DENIED
    assert row.error_code == "unknown_tool"
    assert row.reason == "tool_not_registered"
    assert row.subject_id == stack.subject.id
    assert row.token_jti == stack.agent_jti
    assert row.argument_hash and len(row.argument_hash) == 64
    summary = row.argument_summary or {}
    assert "title" in summary and "message" in summary
    for item in summary.values():
        assert set(item) <= {"type", "length", "sha256"}
    _assert_no_pii_in_row(row, stack)
