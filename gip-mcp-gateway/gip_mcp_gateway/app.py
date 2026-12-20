"""FastAPI-обёртка MCP-шлюза: `/healthz` + MCP на `/mcp` под токеном агента.

- `GET /healthz` — без auth (docker healthcheck), ровно три имени Tool;
- `* /mcp*` — требует `Authorization: Bearer <GATEWAY_AGENT_TOKEN>`
  (`secrets.compare_digest`), иначе 401 JSON до обработки MCP;
- MCP-приложение (`FastMCP.streamable_http_app()`) монтируется в `/`, поэтому
  Streamable HTTP доступен по `/mcp` (путь задаёт сам SDK — `streamable_http_path
  = "/mcp"`; фактический путь зафиксирован в README).
"""

import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from starlette.types import ASGIApp, Receive, Scope, Send

from gip_mcp_gateway import profiles
from gip_mcp_gateway.mcp_server import backend_client, mcp
from gip_mcp_gateway.settings import settings

HEALTH_PATH = "/healthz"
MCP_MOUNT_PATH = "/"
MCP_PROTECTED_PREFIX = "/mcp"


class AgentTokenMiddleware:
    """ASGI-middleware: Bearer-токен агента на защищённом префиксе пути.

    Чистый ASGI (не BaseHTTPMiddleware) — не мешает стримингу MCP.
    """

    def __init__(
        self,
        app: ASGIApp,
        expected_token: str,
        protected_prefix: str = MCP_PROTECTED_PREFIX,
    ) -> None:
        self._app = app
        self._expected_token = expected_token.encode("utf-8")
        self._protected_prefix = protected_prefix.rstrip("/")

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        protected = scope["type"] == "http" and _is_protected_path(
            scope.get("path", ""), self._protected_prefix
        )
        if protected and not self._is_authorized(scope):
            response = JSONResponse(
                {"detail": "Unauthorized"}, status_code=401
            )
            await response(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _is_authorized(self, scope: Scope) -> bool:
        if not self._expected_token:
            return False
        provided = _authorization_header(scope.get("headers") or [])
        if not provided.startswith(b"Bearer "):
            return False
        return secrets.compare_digest(
            provided[len(b"Bearer ") :], self._expected_token
        )


def _is_protected_path(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _authorization_header(headers: list[tuple[bytes, bytes]]) -> bytes:
    for name, value in headers:
        if name.lower() == b"authorization":
            return value.strip()
    return b""


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Старт/останов MCP-сессий Streamable HTTP и закрытие HTTP-клиента backend."""
    session_manager = getattr(mcp, "session_manager", None)
    try:
        if session_manager is None:
            yield
        else:
            async with session_manager.run():
                yield
    finally:
        await backend_client.aclose()


def create_app(
    *,
    agent_token: str | None = None,
    mcp_server: FastMCP | None = None,
) -> FastAPI:
    """Собрать FastAPI-обёртку шлюза.

    `agent_token` — явный токен агента для тестов живого `/mcp`; `None` —
    значение из env (`settings.GATEWAY_AGENT_TOKEN`).
    `mcp_server` — свой MCP-сервер (тесты живого `/mcp` с изолированным
    session manager); `None` — общий `mcp` процесса.
    """
    expected_token = (
        settings.GATEWAY_AGENT_TOKEN if agent_token is None else agent_token
    )
    server = mcp if mcp_server is None else mcp_server
    application = FastAPI(
        title="gip-mcp-gateway",
        version="0.1.0",
        description="MCP-шлюз агентов ГИП-Ассистента (три фиксированных Tool)",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )

    application.add_middleware(
        AgentTokenMiddleware,
        expected_token=expected_token,
        protected_prefix=MCP_PROTECTED_PREFIX,
    )

    @application.get(HEALTH_PATH, tags=["system"])
    async def healthz() -> dict:
        """Health-check контейнера: статус и фиксированный список Tool."""
        return {"status": "ok", "tools": list(profiles.TOOLS)}

    # MCP доступен по `/mcp`: под-приложение SDK содержит маршрут `/mcp`.
    application.mount(MCP_MOUNT_PATH, server.streamable_http_app())
    return application


app = create_app()
