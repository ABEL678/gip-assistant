"""Тесты health-эндпоинта и реестра Tool MCP-шлюза.

Пакет `gip_mcp_gateway` (+ `mcp==1.30.0`) устанавливается отдельно, поэтому
без установки эти тесты падают на ImportError — это ожидаемо.
"""

import pytest
from gip_mcp_gateway.app import app
from gip_mcp_gateway.mcp_server import mcp
from httpx import ASGITransport, AsyncClient

EXPECTED_TOOLS = ["read_rfi_remarks", "create_rfi", "send_notification"]


@pytest.mark.asyncio
async def test_healthz_ok_and_three_tools():
    """/healthz — 200 без auth, ровно три Tool в фиксированном порядке."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://gateway"
    ) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["tools"] == EXPECTED_TOOLS


@pytest.mark.asyncio
async def test_mcp_registry_has_exactly_three_tools():
    """MCP-слой регистрирует ровно три Tool, лишних нет."""
    tools = await mcp.list_tools()
    names = sorted(tool.name for tool in tools)

    assert names == sorted(EXPECTED_TOOLS)
