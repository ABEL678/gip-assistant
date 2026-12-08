"""Тесты периметра MCP-шлюза: токен агента, профиль, отказ scope, JSON-лог.

Пакет `gip_mcp_gateway` (+ `mcp==1.30.0`) устанавливается отдельно, поэтому
без установки эти тесты падают на ImportError — это ожидаемо.
"""

import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from gip_mcp_gateway import profiles, tools
from gip_mcp_gateway.app import app
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.mcp_server import run_tool_call
from httpx import ASGITransport, AsyncClient

SERVICE_TOKEN = "service-token-for-tests"
LOGGER_NAME = "gip_mcp_gateway"

Handler = Callable[[httpx.Request], httpx.Response]


@asynccontextmanager
async def _backend(
    handler: Handler,
    calls: list[httpx.Request] | None = None,
) -> AsyncIterator[BackendClient]:
    """BackendClient поверх httpx.MockTransport (без сети и docker)."""

    def _handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return handler(request)

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://backend"
    ) as http_client:
        yield BackendClient(
            base_url="http://backend",
            service_token=SERVICE_TOKEN,
            client=http_client,
        )


def _gateway_log_records(caplog) -> list[logging.LogRecord]:
    """Только записи логгера gateway (httpx тоже логирует на INFO)."""
    return [record for record in caplog.records if record.name == LOGGER_NAME]


# ---------- токен агента на /mcp ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-token"},
        # не Bearer-схема — тоже отказ
        {"Authorization": SERVICE_TOKEN},
    ],
)
async def test_mcp_requires_agent_token(headers):
    """/mcp без/с неверным Bearer — 401 JSON, MCP не обрабатывается."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://gateway"
    ) as client:
        response = await client.post("/mcp", headers=headers, json={})

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}


# ---------- профиль и неизвестный Tool ----------


@pytest.mark.asyncio
async def test_unknown_tool_rejected_without_backend():
    """Tool вне реестра — ошибка до backend, HTTP-вызовов нет."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        calls.append(request)
        return httpx.Response(200, json={})

    async def _handler_never_called() -> dict:  # pragma: no cover
        raise AssertionError("backend не должен вызываться")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://backend"
    ):
        with pytest.raises(profiles.UnknownToolError):
            await run_tool_call(
                "drop_everything", {}, "agent_rfi", _handler_never_called
            )

    assert calls == []


def test_tool_outside_profile_rejected(monkeypatch):
    """Tool из реестра, но не разрешённый профилю, — ToolNotAllowedError."""
    assert profiles.ALLOWED_TOOLS == frozenset(
        {"read_rfi_remarks", "create_rfi", "send_notification"}
    )

    # В шаге 4.3 единственный рабочий профиль — agent_rfi; урезанный профиль
    # подставляем только на время теста политики.
    monkeypatch.setitem(
        profiles.PROFILES,
        "agent_limited",
        frozenset({profiles.TOOL_READ_RFI_REMARKS}),
    )
    with pytest.raises(profiles.ToolNotAllowedError):
        profiles.ensure_tool_allowed(
            profiles.TOOL_CREATE_RFI, "agent_limited"
        )


def test_unknown_profile_rejected():
    """Неизвестный профиль — UnknownProfileError (без вызова backend)."""
    with pytest.raises(profiles.UnknownProfileError):
        profiles.ensure_tool_allowed(
            profiles.TOOL_READ_RFI_REMARKS, "agent_unknown"
        )


# ---------- чужой scope: отказ без повторов и побочных эффектов ----------


@pytest.mark.asyncio
async def test_foreign_scope_rejected_without_side_effects(caplog):
    """403 backend → один ToolError, ровно один вызов backend, одна строка лога."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403, json={"detail": "scope required: rfi:write"}
        )

    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    async with _backend(handler, calls) as client:

        async def _handler() -> dict:
            return await tools.create_rfi(
                client, project_id=str(uuid4()), title="Нельзя"
            )

        with pytest.raises(tools.ToolError, match="rfi:write"):
            await run_tool_call(
                profiles.TOOL_CREATE_RFI,
                {"project_id": str(uuid4()), "title": "Нельзя"},
                profiles.PROFILE_AGENT_RFI,
                _handler,
            )

    assert len(calls) == 1
    records = _gateway_log_records(caplog)
    assert len(records) == 1
    record = json.loads(records[0].getMessage())
    assert record["tool"] == profiles.TOOL_CREATE_RFI
    assert record["status"].startswith("error")


# ---------- JSON-лог ----------


@pytest.mark.asyncio
async def test_gateway_json_log_per_call(caplog):
    """На каждый вызов — одна JSON-строка; секреты маскируются."""
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    async def _handler() -> dict:
        return {"overdue": []}

    await run_tool_call(
        profiles.TOOL_READ_RFI_REMARKS,
        {
            "project_id": str(uuid4()),
            "include_log": False,
            "service_token": "top-secret-value",
        },
        profiles.PROFILE_AGENT_RFI,
        _handler,
    )

    records = _gateway_log_records(caplog)
    assert len(records) == 1
    message = records[0].getMessage()
    payload = json.loads(message)

    assert set(payload) == {
        "event",
        "tool",
        "args",
        "status",
        "duration_ms",
        "request_id",
    }
    assert payload["tool"] == profiles.TOOL_READ_RFI_REMARKS
    assert payload["status"] == "ok"
    assert isinstance(payload["duration_ms"], (int, float))
    assert payload["request_id"]
    assert payload["args"]["service_token"] == "***"
    assert "top-secret-value" not in message
