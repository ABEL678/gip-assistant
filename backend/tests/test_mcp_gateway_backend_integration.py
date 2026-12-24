"""Интеграционный unit-контур gateway → backend (httpx.ASGITransport + MockTransport).

Gateway и backend собраны вместе без сети/БД: gateway проверяет agent JWT и
пробрасывает оба токена, реальный backend-роутер проверяет подписи, реестры,
отзыв, проект, членство и пишет durable-журнал через collector в fake-репозиторий.
"""

import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from gip_mcp_gateway import profiles, tools
from gip_mcp_gateway.auth import bind_agent, verify_agent_token
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.mcp_server import ToolAccessDeniedError, quota_limiter, run_tool_call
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
)

SECRET = "integration-gateway-secret"
ISSUER = "gip-assistant"
AGENT_AUD = "gip-mcp-gateway"
SERVICE_AUD = "gip-backend"


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


@pytest.mark.asyncio
async def test_gateway_to_backend_create_rfi_revocation_and_durable_log(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    quota_limiter.reset()
    now = _now()

    # --- fake-БД backend ---
    stores = SimpleNamespace(
        subjects=FakeSubjectRepo(),
        agent_tokens=FakeAgentTokenRepo(),
        service_tokens=FakeServiceTokenRepo(),
        tool_calls=FakeToolCallRepo(),
        projects=FakeProjectRepo(),
        users=FakeUserRepo(),
        members=FakeMemberRepo(),
    )
    org_id, foreign_project = uuid4(), uuid4()
    project = Project(name="Проект А", code="P-A", organization_id=org_id)
    stores.projects.items[project.id] = project
    owner = User(
        name="ГИП А",
        role=UserRole.GIP,
        is_active=True,
        organization_id=org_id,
    )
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
        name="rfi-agent-integration",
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
    backend_app.dependency_overrides[get_mcp_agent_token_repo] = (
        lambda: stores.agent_tokens
    )
    backend_app.dependency_overrides[get_gateway_service_token_repo] = (
        lambda: stores.service_tokens
    )
    backend_app.dependency_overrides[get_tool_call_log_repo] = lambda: stores.tool_calls
    backend_app.dependency_overrides[get_project_repo] = lambda: stores.projects
    backend_app.dependency_overrides[get_user_repo] = lambda: stores.users
    backend_app.dependency_overrides[get_project_member_repo] = lambda: stores.members

    rfi_service = AsyncMock()
    rfi_service.create.return_value = Task(
        id=uuid4(),
        project_id=project.id,
        title="Секретный заголовок RFI",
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
    rfi_agent_service.list_overdue.return_value = []
    backend_app.dependency_overrides[get_rfi_service] = lambda: rfi_service
    backend_app.dependency_overrides[get_rfi_agent_service] = lambda: rfi_agent_service
    backend_app.dependency_overrides[get_agent_log_service] = (
        lambda: AgentLogService(repository=AsyncMock())
    )

    principal = verify_agent_token(
        agent_token, SECRET, issuer=ISSUER, audience=AGENT_AUD
    )
    async with httpx.AsyncClient(
        transport=ASGITransport(app=backend_app), base_url="http://backend"
    ) as http_client:
        gateway_client = BackendClient(
            base_url="http://backend",
            service_token=service_token,
            client=http_client,
        )
        with bind_agent(principal, agent_token):
            # 1) create_rfi в своём проекте → success + durable success
            async def create_handler():
                return await tools.create_rfi(
                    gateway_client,
                    project_id=str(project.id),
                    title="Секретный заголовок RFI",
                )

            result = await run_tool_call(
                profiles.TOOL_CREATE_RFI,
                {"project_id": str(project.id), "title": "Секретный заголовок RFI"},
                "agent_rfi",
                create_handler,
                backend=gateway_client,
            )
            assert result["project_id"] == str(project.id)
            rfi_service.create.assert_awaited_once()
            assert len(stores.tool_calls.entries) == 1
            first = stores.tool_calls.entries[0]
            assert first.tool == "create_rfi"
            assert first.decision.value == "allowed"
            assert first.status.value == "success"
            assert first.subject_id == subject.id
            assert first.token_jti == agent_jti
            assert first.project_id == project.id
            assert "Секретный заголовок RFI" not in json.dumps(
                first.argument_summary, ensure_ascii=False
            )

            # 2) чужой проект → deny на gateway до сервиса, durable denied
            async def forbidden_handler():
                raise AssertionError("backend service must not be called")

            with pytest.raises(ToolAccessDeniedError):
                await run_tool_call(
                    profiles.TOOL_CREATE_RFI,
                    {"project_id": str(foreign_project), "title": "Чужой"},
                    "agent_rfi",
                    forbidden_handler,
                    backend=gateway_client,
                )
            assert rfi_service.create.await_count == 1
            assert len(stores.tool_calls.entries) == 2
            denied = stores.tool_calls.entries[1]
            assert denied.decision.value == "denied"
            assert denied.status.value == "denied"
            assert denied.error_code == "project_not_bound"
            assert denied.project_id == project.id

            # 3) отзыв токена в БД → backend 401 на следующем же запросе;
            # gateway фиксирует backend_401 в durable-журнале service-токеном.
            stores.agent_tokens.items[agent_jti].revoked_at = datetime.now(UTC)

            async def revoked_handler():
                return await tools.read_rfi_remarks(
                    gateway_client, str(project.id)
                )

            with pytest.raises(tools.ToolError):
                await run_tool_call(
                    profiles.TOOL_READ_RFI_REMARKS,
                    {"project_id": str(project.id), "include_log": False},
                    "agent_rfi",
                    revoked_handler,
                    backend=gateway_client,
                )
            rfi_agent_service.list_overdue.assert_not_awaited()
            assert len(stores.tool_calls.entries) == 3
            revoked = stores.tool_calls.entries[2]
            assert revoked.tool == "read_rfi_remarks"
            assert revoked.decision.value == "denied"
            assert revoked.status.value == "denied"
            assert revoked.error_code == "backend_401"
