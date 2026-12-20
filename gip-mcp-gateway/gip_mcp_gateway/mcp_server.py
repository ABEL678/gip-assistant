"""MCP-сборка шлюза: FastMCP + ровно три Tool, профиль и JSON-лог вызова.

Слой `mcp` тонкий: обёртки зовут чистые функции из `tools.py`. Проверка
профиля (`profiles.ensure_tool_allowed`) выполняется до вызова backend, поэтому
запрещённый Tool не порождает HTTP-запрос и запись в журнал.

Несуществующий Tool SDK отклоняет ещё до `run_tool_call`
(`ToolManager.call_tool` → `ToolError("Unknown tool: …")`); чтобы отказ
попадал в JSON-лог и на живом MCP-пути, `GatewayFastMCP.call_tool` пишет
строку лога и пробрасывает исключение — ответ SDK (`CallToolResult.isError`)
не меняется (R2, долг 4.3(б)).
"""

import time
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from gip_mcp_gateway import profiles, tools
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.logging_json import log_call
from gip_mcp_gateway.settings import settings

SERVER_NAME = "gip-mcp-gateway"
_UNKNOWN_TOOL_PREFIX = "Unknown tool:"


class GatewayFastMCP(FastMCP):
    """FastMCP с JSON-логом отказа для несуществующего Tool.

    `backend_client` — клиент backend, принадлежащий этому серверу (его
    закрывает lifespan приложения `app.py` вместе с `session_manager`).

    Точка перехвата — живой путь Streamable HTTP → низкоуровневый сервер
    SDK → `FastMCP.call_tool`. Неизвестное имя `ToolManager` отклоняет
    `ToolError("Unknown tool: <name>")`; пишем одну JSON-строку в формате
    `logging_json.log_call` (аргументы маскируются, секреты не логируются) и
    пробрасываем исключение дальше: SDK сам превращает его в
    `CallToolResult(isError=True)`, семантика ответа прежняя.

    Ошибки зарегистрированных Tool сюда не относятся: их ловит
    `run_tool_call` и тоже пишет ровно одну строку лога.
    """

    backend_client: BackendClient | None = None

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        started = time.perf_counter()
        try:
            return await super().call_tool(name, arguments)
        except ToolError as err:
            if str(err).startswith(_UNKNOWN_TOOL_PREFIX):
                log_call(
                    name,
                    arguments,
                    "rejected: unknown_tool",
                    _elapsed_ms(started),
                    uuid4().hex,
                )
            raise


def build_mcp_server(
    client: BackendClient | None = None,
    profile: str | None = None,
) -> FastMCP:
    """Собрать MCP-сервер с фиксированным набором Tool.

    Args:
        client: клиент backend (по умолчанию — из env-настроек).
        profile: профиль агента (по умолчанию — `GATEWAY_AGENT_PROFILE`).
    """
    backend = client if client is not None else BackendClient.from_settings()
    active_profile = profile or settings.GATEWAY_AGENT_PROFILE

    server = GatewayFastMCP(SERVER_NAME)
    # Клиент принадлежит серверу: `create_app(mcp_server=...)` в lifespan
    # запускает session_manager именно этого сервера и закрывает его клиент.
    server.backend_client = backend

    @server.tool()
    async def read_rfi_remarks(
        project_id: str,
        include_log: bool = False,
    ) -> dict[str, Any]:
        """Просроченные RFI проекта; include_log=True — плюс последние записи журнала."""

        async def handler() -> dict[str, Any]:
            return await tools.read_rfi_remarks(
                backend, project_id, include_log=include_log
            )

        return await run_tool_call(
            profiles.TOOL_READ_RFI_REMARKS,
            {"project_id": project_id, "include_log": include_log},
            active_profile,
            handler,
        )

    @server.tool()
    async def create_rfi(
        project_id: str,
        title: str,
        rfi_cause_decision_id: str | None = None,
        rfi_cause_goal_id: str | None = None,
        rfi_due_date: str | None = None,
        rfi_state: str | None = None,
        deadline: str | None = None,
        assignee_id: str | None = None,
        is_complex: bool | None = None,
    ) -> dict[str, Any]:
        """Создать RFI в проекте (единственная бизнес-мутация агента)."""

        async def handler() -> dict[str, Any]:
            return await tools.create_rfi(
                backend,
                project_id=project_id,
                title=title,
                rfi_cause_decision_id=rfi_cause_decision_id,
                rfi_cause_goal_id=rfi_cause_goal_id,
                rfi_due_date=rfi_due_date,
                rfi_state=rfi_state,
                deadline=deadline,
                assignee_id=assignee_id,
                is_complex=is_complex,
            )

        return await run_tool_call(
            profiles.TOOL_CREATE_RFI,
            {
                "project_id": project_id,
                "title": title,
                "rfi_cause_decision_id": rfi_cause_decision_id,
                "rfi_cause_goal_id": rfi_cause_goal_id,
                "rfi_due_date": rfi_due_date,
                "rfi_state": rfi_state,
                "deadline": deadline,
                "assignee_id": assignee_id,
                "is_complex": is_complex,
            },
            active_profile,
            handler,
        )

    @server.tool()
    async def send_notification(
        project_id: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        message: str = "",
    ) -> dict[str, Any]:
        """Записать уведомление агента в журнал (AgentLog, action="notify")."""

        async def handler() -> dict[str, Any]:
            return await tools.send_notification(
                backend,
                project_id=project_id,
                entity_type=entity_type,
                entity_id=entity_id,
                message=message,
            )

        return await run_tool_call(
            profiles.TOOL_SEND_NOTIFICATION,
            {
                "project_id": project_id,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "message": message,
            },
            active_profile,
            handler,
        )

    return server


async def run_tool_call(
    tool: str,
    args: dict[str, Any],
    profile: str,
    handler: Callable[[], Awaitable[Any]],
) -> Any:
    """Выполнить Tool по профилю: ровно одна JSON-строка лога на вызов."""
    started = time.perf_counter()
    request_id = uuid4().hex
    try:
        profiles.ensure_tool_allowed(tool, profile)
        result = await handler()
    except Exception as err:
        log_call(
            tool,
            args,
            f"error: {type(err).__name__}",
            _elapsed_ms(started),
            request_id,
        )
        raise
    log_call(tool, args, "ok", _elapsed_ms(started), request_id)
    return result


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


# Клиент backend — один на процесс; закрывается в lifespan приложения (`app.py`).
backend_client = BackendClient.from_settings()

# Готовый сервер приложения (клиент backend — общий `backend_client`).
mcp = build_mcp_server(client=backend_client)
