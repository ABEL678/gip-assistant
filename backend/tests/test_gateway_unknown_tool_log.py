"""R2, долг 4.3(б): отказ неизвестного Tool на ЖИВОМ MCP-пути → JSON-лог.

Путь — не прямой `run_tool_call`, а полный Streamable HTTP: MCP-клиент SDK
(`streamable_http_client` + `ClientSession`) → ASGI-приложение gateway
(`POST /mcp` под токеном агента) → низкоуровневый сервер SDK → `FastMCP`.
Так доказывается, что JSON-строка отказа пишется именно там, куда приходит
реальный вызов, а не только в unit-обёртке.

Ответ не подменяется: SDK по-прежнему отдаёт `CallToolResult.isError=true`
с текстом `Unknown tool: <name>`. Секреты из аргументов в лог не попадают.

Каждый тест собирает свой MCP-сервер: `session_manager.run()` допускается
один раз на инстанс, а общий `mcp` процесса используют остальные тесты.
"""

from __future__ import annotations

import json
import logging

import httpx
import pytest
from gip_mcp_gateway.app import create_app
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.mcp_server import build_mcp_server
from httpx import ASGITransport
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

AGENT_TOKEN = "agent-token-for-live-tests"
LOGGER_NAME = "gip_mcp_gateway"
#: Host из разрешённых транспортом FastMCP (`127.0.0.1:*`) — иначе 421.
BASE_URL = "http://127.0.0.1:8080"


def _gateway_log_records(caplog) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == LOGGER_NAME]


def _build_live_stack():
    """Свой MCP-сервер + приложение gateway + mock-backend (не вызывается)."""

    def _no_backend(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(500, json={"detail": "backend must not be called"})

    backend_http = httpx.AsyncClient(
        transport=httpx.MockTransport(_no_backend), base_url="http://backend"
    )
    server = build_mcp_server(
        client=BackendClient(
            base_url="http://backend",
            service_token="service-token-unused",
            client=backend_http,
        )
    )
    app = create_app(agent_token=AGENT_TOKEN, mcp_server=server)
    return app, server, backend_http


async def _call_unknown_tool(server, app, name: str, arguments: dict):
    """Живой MCP-вызов: initialize → tools/call поверх Streamable HTTP."""
    http_client = httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
    )
    async with http_client:
        async with streamable_http_client(
            f"{BASE_URL}/mcp", http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.call_tool(name, arguments)


@pytest.mark.asyncio
async def test_unknown_tool_over_live_mcp_path_is_logged(caplog):
    """Живой `/mcp`: неизвестный Tool → одна JSON-строка отказа, ответ прежний."""
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    app, server, backend_http = _build_live_stack()
    try:
        async with server.session_manager.run():
            result = await _call_unknown_tool(
                server,
                app,
                "drop_everything",
                {
                    "project_id": "00000000-0000-0000-0000-000000000000",
                    "service_token": "top-secret-value",
                    "message": "секретное тело",
                },
            )
    finally:
        await backend_http.aclose()

    # Семантика ответа SDK не изменена: isError + текст «Unknown tool: ...».
    assert result.isError is True
    text = "".join(
        block.text
        for block in result.content
        if getattr(block, "type", None) == "text"
    )
    assert "Unknown tool: drop_everything" in text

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
    assert payload["event"] == "mcp_tool_call"
    assert payload["tool"] == "drop_everything"
    assert payload["status"] == "rejected: unknown_tool"
    assert isinstance(payload["duration_ms"], (int, float))
    assert payload["request_id"]
    # Секрет по ключу маскируется; значение токена в строке лога отсутствует.
    assert payload["args"]["service_token"] == "***"
    assert "top-secret-value" not in message
    assert AGENT_TOKEN not in message


@pytest.mark.asyncio
async def test_unknown_tool_long_name_is_truncated_in_log(caplog):
    """Имя неизвестного Tool приходит от клиента — в лог оно попадает
    укороченным (иначе одна строка лога раздувается на весь payload)."""
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    app, server, backend_http = _build_live_stack()
    try:
        async with server.session_manager.run():
            result = await _call_unknown_tool(server, app, "x" * 1000, {})
    finally:
        await backend_http.aclose()

    assert result.isError is True
    records = _gateway_log_records(caplog)
    assert len(records) == 1
    payload = json.loads(records[0].getMessage())
    assert payload["tool"] == "x" * 200
    assert payload["status"] == "rejected: unknown_tool"
