"""Gateway G-B03/G-B04: JWT-middleware, durable-журнал, квоты, таймауты.

Backend замокан на httpx.MockTransport: проверяются заголовки проброса
(`Authorization` service + `X-Agent-Token` + `X-Request-Id`), отсутствие
сырых ПД в журнале и остановка вызова при квоте/таймауте.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from gip_mcp_gateway import profiles, tools
from gip_mcp_gateway.app import AgentTokenMiddleware
from gip_mcp_gateway.auth import (
    InvalidAgentTokenError,
    current_agent,
    verify_agent_token,
)
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.mcp_server import (
    ToolAccessDeniedError,
    ToolTimeoutError,
    build_mcp_server,
    quota_limiter,
    run_tool_call,
    run_unknown_tool,
)
from gip_mcp_gateway.settings import settings
from httpx import ASGITransport, AsyncClient
from mcp.server.fastmcp.exceptions import ToolError as FastMCPToolError

SECRET = "gateway-unit-secret"
ISSUER = "gip-assistant"
AGENT_AUD = "gip-mcp-gateway"
SERVICE_TOKEN = "service-jwt-for-tests"
LOGGER_NAME = "gip_mcp_gateway"
ALL_SCOPES = ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"]


def _mint_agent_jwt(
    *,
    project_id: UUID | None = None,
    subject_id: UUID | None = None,
    owner_user_id: UUID | None = None,
    jti: UUID | None = None,
    profile: str = "agent_rfi",
    scopes: list[str] | None = None,
    now: datetime | None = None,
    ttl: int = 3600,
    issuer: str = ISSUER,
    audience: str = AGENT_AUD,
    secret: str = SECRET,
) -> tuple[str, UUID, UUID]:
    from backend.src.adapters.security.gateway_token import issue_agent_token

    project_id = project_id or uuid4()
    subject_id = subject_id or uuid4()
    jti = jti or uuid4()
    token = issue_agent_token(
        secret,
        subject_id=subject_id,
        project_id=project_id,
        organization_id=uuid4(),
        owner_user_id=owner_user_id or uuid4(),
        profile=profile,
        scopes=ALL_SCOPES if scopes is None else scopes,
        jti=jti,
        ttl_seconds=ttl,
        issuer=issuer,
        audience=audience,
        now=now or datetime.now(UTC),
    )
    return token, subject_id, project_id


def _principal(token: str):
    return verify_agent_token(token, SECRET, issuer=ISSUER, audience=AGENT_AUD)


def _stdout_records(caplog) -> list[dict]:
    records = []
    for record in caplog.records:
        if record.name != LOGGER_NAME:
            continue
        try:
            parsed = json.loads(record.getMessage())
        except ValueError:
            continue
        if parsed.get("event") == "mcp_tool_call":
            records.append(parsed)
    return records


class _MockBackend:
    """httpx.MockTransport: data-запросы и collector раздельно."""

    def __init__(self, data_status: int = 200, data_json=None) -> None:
        self.data_status = data_status
        self.data_json = [] if data_json is None else data_json
        self.data_calls: list[httpx.Request] = []
        self.audits: list[tuple[httpx.Request, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/agent-gateway/tool-calls":
            payload = json.loads(request.content)
            self.audits.append((request, payload))
            return httpx.Response(201, json={"id": str(uuid4()), **payload})
        self.data_calls.append(request)
        return httpx.Response(self.data_status, json=self.data_json)


@asynccontextmanager
async def _client(backend: _MockBackend) -> AsyncIterator[BackendClient]:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(backend), base_url="http://backend"
    ) as http_client:
        yield BackendClient(
            base_url="http://backend",
            service_token=SERVICE_TOKEN,
            client=http_client,
        )


# ---------- middleware: подпись/audience/issuer/срок/контекст ----------


def _protected_app() -> FastAPI:
    app = FastAPI()

    @app.get("/protected/whoami")
    async def whoami() -> dict:
        context = current_agent()
        assert context is not None
        return {
            "subject_id": str(context.principal.subject_id),
            "project_id": str(context.principal.project_id),
            "jti": str(context.principal.jti),
        }

    app.add_middleware(
        AgentTokenMiddleware,
        secret=SECRET,
        issuer=ISSUER,
        audience=AGENT_AUD,
        protected_prefix="/protected",
    )
    return app


@pytest.mark.asyncio
async def test_middleware_accepts_valid_token_and_binds_context():
    project_id = uuid4()
    token, subject_id, _ = _mint_agent_jwt(project_id=project_id)
    transport = ASGITransport(app=_protected_app())
    async with AsyncClient(transport=transport, base_url="http://gateway") as c:
        response = await c.get(
            "/protected/whoami", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200, response.text
    assert response.json()["subject_id"] == str(subject_id)
    assert response.json()["project_id"] == str(project_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["missing", "garbage", "expired", "aud", "iss", "use"])
async def test_middleware_rejects_bad_tokens(kind):
    now = datetime.now(UTC)
    if kind == "missing":
        headers = {}
    elif kind == "garbage":
        headers = {"Authorization": "Bearer not-a-jwt"}
    else:
        token, _, _ = _mint_agent_jwt(
            now=now - timedelta(hours=2) if kind == "expired" else now,
            ttl=60 if kind == "expired" else 3600,
            audience="other-aud" if kind == "aud" else AGENT_AUD,
            issuer="other-iss" if kind == "iss" else ISSUER,
            secret="other-secret" if kind == "use" else SECRET,
        )
        headers = {"Authorization": f"Bearer {token}"}
    transport = ASGITransport(app=_protected_app())
    async with AsyncClient(transport=transport, base_url="http://gateway") as c:
        response = await c.get("/protected/whoami", headers=headers)
    assert response.status_code == 401


def test_verify_agent_token_requires_claims():
    with pytest.raises(InvalidAgentTokenError):
        verify_agent_token("not-a-jwt", SECRET, issuer=ISSUER, audience=AGENT_AUD)


# ---------- успешный вызов: проброс обоих токенов и durable success ----------


@pytest.mark.asyncio
async def test_create_rfi_success_durable_and_headers(monkeypatch, caplog):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    quota_limiter.reset()
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    token, subject_id, project_id = _mint_agent_jwt()
    principal = _principal(token)
    backend = _MockBackend(
        data_status=201,
        data_json={"id": str(uuid4()), "project_id": str(project_id), "title": "Секрет"},
    )

    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as audit_client:
        with bind_agent(principal, token):
            async def same_client_handler():
                return await tools.create_rfi(
                    audit_client,
                    project_id=str(project_id),
                    title="Секретный заголовок RFI",
                )

            result = await run_tool_call(
                profiles.TOOL_CREATE_RFI,
                {"project_id": str(project_id), "title": "Секретный заголовок RFI"},
                "agent_rfi",
                same_client_handler,
                backend=audit_client,
            )

    assert result["project_id"] == str(project_id)
    assert len(backend.data_calls) == 1
    data_call = backend.data_calls[0]
    assert data_call.headers["Authorization"] == f"Bearer {SERVICE_TOKEN}"
    assert data_call.headers["X-Agent-Token"] == token
    assert data_call.headers["X-Request-Id"]

    assert len(backend.audits) == 1
    audit_request, payload = backend.audits[0]
    assert audit_request.headers["Authorization"] == f"Bearer {SERVICE_TOKEN}"
    assert "X-Agent-Token" not in audit_request.headers
    assert payload["subject_id"] == str(subject_id)
    assert payload["token_jti"] == str(principal.jti)
    assert payload["project_id"] == str(project_id)
    assert payload["profile"] == "agent_rfi"
    assert payload["tool"] == "create_rfi"
    assert payload["required_scope"] == "rfi:write"
    assert payload["decision"] == "allowed"
    assert payload["status"] == "success"
    assert payload["error_code"] is None
    assert payload["request_id"] == data_call.headers["X-Request-Id"]
    assert payload["correlation_id"] == payload["request_id"]
    assert len(payload["argument_hash"]) == 64
    assert payload["argument_bytes"] > 0
    assert payload["argument_summary"]["title"]["type"] == "str"
    assert payload["argument_summary"]["title"]["length"] == len(
        "Секретный заголовок RFI"
    )
    assert "Секретный заголовок RFI" not in json.dumps(payload, ensure_ascii=False)
    assert token not in json.dumps(payload)
    assert SERVICE_TOKEN not in json.dumps(payload)
    # stdout-диагностика тоже не содержит текста RFI
    stdout = _stdout_records(caplog)
    assert len(stdout) == 1
    assert stdout[0]["status"] == "ok"
    assert stdout[0]["args"]["title"] == "***"
    assert "Секретный заголовок RFI" not in caplog.text


# ---------- отказы локальной политики и durable denied ----------


@pytest.mark.asyncio
async def test_foreign_project_denied_locally_and_logged(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    quota_limiter.reset()
    token, subject_id, bound_project = _mint_agent_jwt()
    foreign_project = uuid4()
    backend = _MockBackend(data_status=200, data_json=[])
    called = {"handler": 0}

    async def handler():
        called["handler"] += 1
        return []

    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(ToolAccessDeniedError, match="not bound"):
                await run_tool_call(
                    profiles.TOOL_CREATE_RFI,
                    {"project_id": str(foreign_project), "title": "Чужой"},
                    "agent_rfi",
                    handler,
                    backend=client,
                )

    assert called["handler"] == 0
    assert backend.data_calls == []
    assert len(backend.audits) == 1
    payload = backend.audits[0][1]
    assert payload["decision"] == "denied"
    assert payload["status"] == "denied"
    assert payload["error_code"] == "project_not_bound"
    assert payload["project_id"] == str(bound_project)
    assert payload["subject_id"] == str(subject_id)
    assert "Чужой" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.asyncio
async def test_agent_log_without_project_denied_and_logged(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    quota_limiter.reset()
    token, _, _ = _mint_agent_jwt()
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(ToolAccessDeniedError, match="project_id required"):
                await run_tool_call(
                    profiles.TOOL_SEND_NOTIFICATION,
                    {"project_id": None, "message": "ПД"},
                    "agent_rfi",
                    lambda: asyncio.sleep(0),
                    backend=client,
                )
    assert backend.data_calls == []
    payload = backend.audits[0][1]
    assert payload["tool"] == "send_notification"
    assert payload["error_code"] == "project_required"
    assert payload["decision"] == "denied"
    assert "ПД" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.asyncio
async def test_wrong_scope_denied_and_logged(monkeypatch):
    quota_limiter.reset()
    token, _, project_id = _mint_agent_jwt(scopes=["rfi:read"])
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async def handler():
        raise AssertionError("handler must not run")

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(ToolAccessDeniedError, match="scope required: rfi:write"):
                await run_tool_call(
                    profiles.TOOL_CREATE_RFI,
                    {"project_id": str(project_id), "title": "x"},
                    "agent_rfi",
                    handler,
                    backend=client,
                )
    assert backend.data_calls == []
    payload = backend.audits[0][1]
    assert payload["decision"] == "denied"
    assert payload["error_code"] == "scope_required"
    assert payload["reason"] == "scope_required:rfi:write"


@pytest.mark.asyncio
async def test_wrong_profile_denied_and_logged():
    token, _, _ = _mint_agent_jwt(profile="other_profile")
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async def handler():
        raise AssertionError("handler must not run")

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(profiles.UnknownProfileError):
                await run_tool_call(
                    profiles.TOOL_READ_RFI_REMARKS,
                    {"project_id": str(uuid4()), "include_log": False},
                    "agent_rfi",
                    handler,
                    backend=client,
                )
    assert backend.data_calls == []
    payload = backend.audits[0][1]
    assert payload["profile"] == "other_profile"
    assert payload["decision"] == "denied"
    assert payload["error_code"] == "unknown_profile"


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [401, 403, 404])
async def test_backend_auth_denial_logged_as_denied(monkeypatch, status_code):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    quota_limiter.reset()
    token, _, project_id = _mint_agent_jwt()
    backend = _MockBackend(
        data_status=status_code, data_json={"detail": "denied"}
    )
    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):

            async def handler():
                return await tools.read_rfi_remarks(client, str(project_id))

            with pytest.raises(tools.ToolError):
                await run_tool_call(
                    profiles.TOOL_READ_RFI_REMARKS,
                    {"project_id": str(project_id), "include_log": False},
                    "agent_rfi",
                    handler,
                    backend=client,
                )
    assert len(backend.data_calls) == 1
    assert len(backend.audits) == 1
    payload = backend.audits[0][1]
    assert payload["decision"] == "denied"
    assert payload["status"] == "denied"
    assert payload["error_code"] == f"backend_{status_code}"


# ---------- неизвестный Tool: перехват до SDK + durable ----------


@pytest.mark.asyncio
async def test_unknown_tool_intercepted_by_mcp_and_logged():
    token, subject_id, project_id = _mint_agent_jwt()
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        server = build_mcp_server(client=client)
        with bind_agent(_principal(token), token):
            with pytest.raises(profiles.UnknownToolError, match="drop_everything"):
                await server.call_tool(
                    "drop_everything",
                    {"project_id": str(project_id), "message": "секретный текст"},
                )
    assert backend.data_calls == []
    assert len(backend.audits) == 1
    payload = backend.audits[0][1]
    assert payload["tool"] == "drop_everything"
    assert payload["subject_id"] == str(subject_id)
    assert payload["decision"] == "denied"
    assert payload["status"] == "denied"
    assert payload["error_code"] == "unknown_tool"
    assert payload["reason"] == "tool_not_registered"
    assert "секретный текст" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.asyncio
async def test_unknown_tool_name_is_sanitized_in_journal():
    token, _, _ = _mint_agent_jwt()
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(profiles.UnknownToolError):
                await run_unknown_tool(
                    "evil tool with spaces/secret", {}, "agent_rfi", client
                )
    payload = backend.audits[0][1]
    assert payload["tool"] == "invalid_tool"


@pytest.mark.asyncio
async def test_sdk_argument_validation_error_is_logged():
    token, _, _ = _mint_agent_jwt()
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async with _client(backend) as client:
        server = build_mcp_server(client=client)
        with bind_agent(_principal(token), token):
            with pytest.raises(FastMCPToolError):
                # нет обязательного project_id: SDK отклонит до run_tool_call
                await server.call_tool(profiles.TOOL_READ_RFI_REMARKS, {})
    assert backend.data_calls == []
    assert len(backend.audits) == 1
    payload = backend.audits[0][1]
    assert payload["tool"] == profiles.TOOL_READ_RFI_REMARKS
    assert payload["status"] == "error"
    assert payload["error_code"] == "invalid_arguments"
    assert payload["reason"] == "sdk_validation_error"


# ---------- квоты и таймауты ----------


@pytest.mark.asyncio
async def test_quota_exceeded_stops_call_and_logs_deny(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    quota_limiter.reset()
    token, _, project_id = _mint_agent_jwt()
    backend = _MockBackend()
    calls = {"handler": 0}
    from gip_mcp_gateway.auth import bind_agent

    async def handler():
        calls["handler"] += 1
        return {"overdue": []}

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            await run_tool_call(
                profiles.TOOL_READ_RFI_REMARKS,
                {"project_id": str(project_id), "include_log": False},
                "agent_rfi",
                handler,
                backend=client,
            )
            with pytest.raises(ToolAccessDeniedError, match="quota exceeded: tool"):
                await run_tool_call(
                    profiles.TOOL_READ_RFI_REMARKS,
                    {"project_id": str(project_id), "include_log": False},
                    "agent_rfi",
                    handler,
                    backend=client,
                )
    assert calls["handler"] == 1
    statuses = [payload["status"] for _, payload in backend.audits]
    assert statuses == ["success", "denied"]
    denied = backend.audits[1][1]
    assert denied["error_code"] == "quota_exceeded"
    assert denied["reason"] == "quota_exceeded:tool"
    assert denied["decision"] == "denied"


@pytest.mark.asyncio
async def test_tool_timeout_stops_handler_and_logs_error(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", "")
    monkeypatch.setattr(settings, "GATEWAY_TOOL_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(settings, "GATEWAY_TOOL_TIMEOUT_OVERRIDES_JSON", "")
    quota_limiter.reset()
    token, _, project_id = _mint_agent_jwt()
    backend = _MockBackend()
    from gip_mcp_gateway.auth import bind_agent

    async def slow_handler():
        await asyncio.sleep(1)
        return "never"

    async with _client(backend) as client:
        with bind_agent(_principal(token), token):
            with pytest.raises(ToolTimeoutError, match="tool timeout"):
                await run_tool_call(
                    profiles.TOOL_READ_RFI_REMARKS,
                    {"project_id": str(project_id), "include_log": False},
                    "agent_rfi",
                    slow_handler,
                    backend=client,
                )
    assert backend.data_calls == []
    assert len(backend.audits) == 1
    payload = backend.audits[0][1]
    assert payload["decision"] == "allowed"
    assert payload["status"] == "error"
    assert payload["error_code"] == "timeout"
    assert payload["reason"] == "tool_timeout"


def test_quota_tool_override_parsed(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_SUBJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_PROJECT", 1000)
    monkeypatch.setattr(settings, "GATEWAY_QUOTA_PER_TOOL", 100)
    monkeypatch.setattr(
        settings, "GATEWAY_QUOTA_TOOL_OVERRIDES_JSON", '{"create_rfi": 1}'
    )
    quota_limiter.reset()
    assert quota_limiter.allow(subject_id="s", project_id="p", tool="create_rfi") is None
    assert (
        quota_limiter.allow(subject_id="s", project_id="p", tool="create_rfi")
        == "tool"
    )
    assert quota_limiter.allow(subject_id="s", project_id="p", tool="read_rfi_remarks") is None


# ---------- MAJOR-1: MCP create_rfi не создаёт привилегированных состояний ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state", ["escalated", "closed", "answered", "registered", "sent"]
)
async def test_mcp_create_rfi_privileged_state_rejected_without_backend(state):
    """MCP-вызов create_rfi с привилегированным состоянием отклоняется до
    backend: ни создания RFI, ни записи durable-журнала (backend не вызван)."""
    project_id = uuid4()
    backend = _MockBackend(
        data_status=201,
        data_json={
            "id": str(uuid4()),
            "project_id": str(project_id),
            "title": "Нельзя",
        },
    )
    async with _client(backend) as audit_client:
        server = build_mcp_server(client=audit_client)
        with pytest.raises(FastMCPToolError, match="rfi_state"):
            await server.call_tool(
                "create_rfi",
                {
                    "project_id": str(project_id),
                    "title": "Эскалировать в обход confirm",
                    "rfi_state": state,
                },
            )

    assert backend.data_calls == []
    assert backend.audits == []


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{}, {"rfi_state": "open"}])
async def test_mcp_create_rfi_open_state_success_sends_open(extra):
    """Валидный вызов (без rfi_state / open) проходит и шлёт backend ``open``."""
    project_id = uuid4()
    backend = _MockBackend(
        data_status=201,
        data_json={
            "id": str(uuid4()),
            "project_id": str(project_id),
            "title": "RFI агента",
            "rfi_state": "open",
        },
    )
    async with _client(backend) as audit_client:
        server = build_mcp_server(client=audit_client)
        await server.call_tool(
            "create_rfi",
            {
                "project_id": str(project_id),
                "title": "RFI агента",
                **extra,
            },
        )

    assert len(backend.data_calls) == 1
    data_call = backend.data_calls[0]
    assert data_call.method == "POST"
    assert data_call.url.path == "/api/agent-gateway/rfis"
    assert json.loads(data_call.content)["rfi_state"] == "open"


@pytest.mark.asyncio
async def test_mcp_create_rfi_schema_allows_only_open_or_null():
    """Схема Tool не предлагает агенту иных состояний, кроме open/null."""
    server = build_mcp_server()
    tools_list = await server.list_tools()
    create = next(t for t in tools_list if t.name == "create_rfi")
    rfi_state_schema = create.inputSchema["properties"]["rfi_state"]
    variants = rfi_state_schema["anyOf"]
    assert {"const": "open", "type": "string"} in variants
    assert {"type": "null"} in variants
    assert len(variants) == 2
