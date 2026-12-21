"""Тесты доверенного collector durable-журнала `POST /tool-calls` (G-B04)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.dependencies import get_app_settings, get_db_session
from backend.src.adapters.api.gateway_auth import (
    get_gateway_service_token_repo,
    get_tool_call_log_repo,
)
from backend.src.adapters.api.routes.agent_gateway import router
from backend.src.adapters.security.gateway_token import issue_service_token
from backend.src.domain.entities.mcp_security import GatewayServiceToken
from backend.src.domain.value_objects.mcp_security import (
    ToolCallDecision,
    ToolCallStatus,
)
from backend.tests.mcp_security_utils import FakeServiceTokenRepo, FakeToolCallRepo

SECRET = "collector-test-secret"
ISSUER = "gip-assistant"
SERVICE_AUD = "gip-backend"
ALL_SCOPES = ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"]


def _mint_service(stores, *, scopes=None, revoked=False) -> str:
    now = datetime.now(UTC).replace(microsecond=0)
    jti = uuid4()
    effective = list(scopes if scopes is not None else ["gateway:proxy", "audit:write"])
    token = issue_service_token(
        SECRET,
        jti=jti,
        scopes=effective,
        ttl_seconds=3600,
        issuer=ISSUER,
        audience=SERVICE_AUD,
        now=now,
    )
    stores.service_tokens.items[jti] = GatewayServiceToken(
        jti=jti,
        scopes=effective,
        expires_at=now + timedelta(seconds=3600),
        revoked_at=now if revoked else None,
    )
    return token


class _Stores:
    def __init__(self) -> None:
        self.tool_calls = FakeToolCallRepo()
        self.service_tokens = FakeServiceTokenRepo()


@pytest.fixture
def stores() -> _Stores:
    return _Stores()


@pytest.fixture
def actor(stores: _Stores):
    return SimpleNamespace(
        subject_id=uuid4(),
        subject_name="rfi-agent-a",
        project_id=uuid4(),
        service_token=_mint_service(stores),
    )


@pytest.fixture
def collector_app(stores: _Stores) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _empty_session():
        yield None

    app.dependency_overrides[get_db_session] = _empty_session
    app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET,
        GATEWAY_TOKEN_ISSUER=ISSUER,
        GATEWAY_AGENT_AUDIENCE="gip-mcp-gateway",
        GATEWAY_SERVICE_AUDIENCE=SERVICE_AUD,
    )
    app.dependency_overrides[get_gateway_service_token_repo] = (
        lambda: stores.service_tokens
    )
    app.dependency_overrides[get_tool_call_log_repo] = lambda: stores.tool_calls
    return app


@pytest.fixture
async def client(collector_app: FastAPI):
    async with AsyncClient(
        transport=ASGITransport(app=collector_app), base_url="http://test"
    ) as c:
        yield c
    collector_app.dependency_overrides.clear()


def _log_payload(actor, **overrides):
    payload = {
        "request_id": "req-1",
        "correlation_id": "req-1",
        "subject_id": str(actor.subject_id),
        "subject_name": actor.subject_name,
        "token_jti": str(uuid4()),
        "project_id": str(actor.project_id),
        "profile": "agent_rfi",
        "tool": "create_rfi",
        "scopes": ALL_SCOPES,
        "required_scope": "rfi:write",
        "decision": "allowed",
        "status": "success",
        "duration_ms": 12,
        "argument_bytes": 120,
        "argument_hash": "a" * 64,
        "argument_summary": {
            "title": {"type": "str", "length": 5, "sha256": "b" * 64}
        },
        "error_code": None,
        "reason": None,
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_collector_accepts_tool_call_log(client, stores, actor):
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {actor.service_token}"},
        json=_log_payload(actor),
    )
    assert response.status_code == 201, response.text
    assert len(stores.tool_calls.entries) == 1
    entry = stores.tool_calls.entries[0]
    assert entry.tool == "create_rfi"
    assert entry.decision == ToolCallDecision.ALLOWED
    assert entry.status == ToolCallStatus.SUCCESS
    assert entry.argument_summary == {
        "title": {"type": "str", "length": 5, "sha256": "b" * 64}
    }


@pytest.mark.asyncio
async def test_collector_forbids_raw_arguments(client, stores, actor):
    payload = _log_payload(actor, title="Секретный заголовок RFI")
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {actor.service_token}"},
        json=payload,
    )
    assert response.status_code == 422
    assert stores.tool_calls.entries == []


@pytest.mark.asyncio
async def test_collector_forbids_raw_text_in_summary(client, stores, actor):
    payload = _log_payload(
        actor, argument_summary={"title": {"type": "str", "value": "ПД"}}
    )
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {actor.service_token}"},
        json=payload,
    )
    assert response.status_code == 422
    assert stores.tool_calls.entries == []


@pytest.mark.asyncio
async def test_collector_forbids_unsafe_summary_key(client, stores, actor):
    payload = _log_payload(
        actor,
        argument_summary={
            "Иван Иванов": {"type": "str", "length": 1, "sha256": "c" * 64}
        },
    )
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {actor.service_token}"},
        json=payload,
    )
    assert response.status_code == 422
    assert stores.tool_calls.entries == []


@pytest.mark.asyncio
async def test_collector_requires_audit_scope(client, stores, actor):
    token = _mint_service(stores, scopes=["gateway:proxy"])
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {token}"},
        json=_log_payload(actor),
    )
    assert response.status_code == 403
    assert stores.tool_calls.entries == []


@pytest.mark.asyncio
async def test_collector_rejects_revoked_service_token(client, stores, actor):
    token = _mint_service(stores, revoked=True)
    response = await client.post(
        "/api/agent-gateway/tool-calls",
        headers={"Authorization": f"Bearer {token}"},
        json=_log_payload(actor),
    )
    assert response.status_code == 401
    assert stores.tool_calls.entries == []
