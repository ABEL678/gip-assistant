"""G-B07: сервисный субъект MCP — организация субъекта/проекта/владельца.

`GatewayAccessGuard.authorize`: организация обязана быть задана и совпадать у
субъекта, проекта и владельца-человека; NULL с любой стороны и чужая
организация — 403 `organization mismatch` до вызова сервиса. Проверки G-B03
(членство владельца, профиль, scope, роль) сохранены. Положительный контроль —
200. См. `_analysis/mpi_gip_GB07_report.md`.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.gateway_auth import (
    get_gateway_service_token_repo,
    get_mcp_agent_token_repo,
    get_mcp_subject_repo,
    get_tool_call_log_repo,
)
from backend.src.adapters.api.routes.agent_gateway import router as gw_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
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
from backend.tests.test_agent_gateway_routes import (
    AGENT_AUD,
    ISSUER,
    SECRET,
    SERVICE_AUD,
    _mint_agent,
    _mint_service,
)

ORG_A = uuid4()
ORG_B = uuid4()


# =========== 5. Сервисный субъект MCP: организация обязательна ===========


async def _gateway_response(
    *,
    subject_org,
    project_org,
    owner_org,
    membership=True,
):
    """Собрать gateway-приложение и вызвать overdue; вернуть (response, service)."""
    stores = SimpleNamespace(
        subjects=FakeSubjectRepo(),
        agent_tokens=FakeAgentTokenRepo(),
        service_tokens=FakeServiceTokenRepo(),
        tool_calls=FakeToolCallRepo(),
        projects=FakeProjectRepo(),
        users=FakeUserRepo(),
        members=FakeMemberRepo(),
    )
    project = Project(
        name="P", code=f"P-{uuid4().hex[:8]}", organization_id=project_org
    )
    stores.projects.items[project.id] = project
    owner = User(
        name="owner", role=UserRole.GIP, is_active=True,
        organization_id=owner_org,
    )
    stores.users.items[owner.id] = owner
    if membership:
        stores.members.items[(project.id, owner.id)] = ProjectMember(
            project_id=project.id, user_id=owner.id,
            role_in_project=ProjectMemberRole.GIP,
        )
    subject = make_subject(
        project_id=project.id,
        owner_user_id=owner.id,
        organization_id=subject_org,
        name=f"rfi-agent-{uuid4().hex[:6]}",
    )
    stores.subjects.items[subject.id] = subject
    agent_token = _mint_agent(stores, subject)
    service_token = _mint_service(stores)
    service = AsyncMock()
    service.list_overdue = AsyncMock(return_value=[])
    service.list_log = AsyncMock(return_value=[])

    app = FastAPI()
    app.include_router(gw_router)

    async def _session():
        yield None

    app.dependency_overrides[deps.get_db_session] = _session
    app.dependency_overrides[deps.get_app_settings] = lambda: SimpleNamespace(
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
    app.dependency_overrides[deps.get_project_repo] = lambda: stores.projects
    app.dependency_overrides[deps.get_user_repo] = lambda: stores.users
    app.dependency_overrides[deps.get_project_member_repo] = lambda: stores.members
    app.dependency_overrides[deps.get_rfi_agent_service] = lambda: service
    app.dependency_overrides[deps.get_rfi_service] = lambda: AsyncMock()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get(
            f"/api/agent-gateway/rfis/overdue?project_id={project.id}",
            headers={
                "Authorization": f"Bearer {service_token}",
                "X-Agent-Token": agent_token,
            },
        )
    return response, service


@pytest.mark.asyncio
async def test_gateway_subject_org_null_is_denied():
    response, service = await _gateway_response(
        subject_org=None, project_org=ORG_A, owner_org=ORG_A
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_project_org_null_is_denied():
    response, service = await _gateway_response(
        subject_org=ORG_A, project_org=None, owner_org=ORG_A
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_both_null_is_denied_not_equality():
    """Регресс: NULL == NULL больше не проходит проверку организации."""
    response, service = await _gateway_response(
        subject_org=None, project_org=None, owner_org=None
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_owner_org_null_is_denied():
    response, service = await _gateway_response(
        subject_org=ORG_A, project_org=ORG_A, owner_org=None
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_owner_other_org_is_denied():
    response, service = await _gateway_response(
        subject_org=ORG_A, project_org=ORG_A, owner_org=ORG_B
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_subject_other_org_is_denied():
    response, service = await _gateway_response(
        subject_org=ORG_B, project_org=ORG_A, owner_org=ORG_A
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "organization mismatch"
    service.list_overdue.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_same_org_is_allowed():
    response, service = await _gateway_response(
        subject_org=ORG_A, project_org=ORG_A, owner_org=ORG_A
    )
    assert response.status_code == 200, response.text
    service.list_overdue.assert_awaited_once()


@pytest.mark.asyncio
async def test_gateway_membership_still_required():
    """G-B03 сохранён: без фактического членства владельца — 403."""
    response, service = await _gateway_response(
        subject_org=ORG_A, project_org=ORG_A, owner_org=ORG_A, membership=False
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "project membership required"
    service.list_overdue.assert_not_awaited()


