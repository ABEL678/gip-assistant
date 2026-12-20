"""FastAPI-обёртка MCP-шлюза: `/healthz` + MCP на `/mcp` под токеном агента.

- `GET /healthz` — без auth (docker healthcheck), ровно три имени Tool;
- `* /mcp*` — требует `Authorization: Bearer <GATEWAY_AGENT_TOKEN>`
  (`secrets.compare_digest`), иначе 401 JSON до обработки MCP;
- MCP-приложение (`FastMCP.streamable_http_app()`) монтируется в `/`, поэтому
  Streamable HTTP доступен по `/mcp` (путь задаёт сам SDK — `streamable_http_path
  = "/mcp"`; фактический путь зафиксирован в README).
"""

import secrets
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from starlette.types import ASGIApp, Receive, Scope, Send

from gip_mcp_gateway import profiles
from gip_mcp_gateway.backend_client import BackendClient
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


def _build_lifespan(
    server: FastMCP, client: BackendClient | None
) -> Callable[[FastAPI], AbstractAsyncContextManager]:
    """Lifespan конкретного приложения: только его MCP-сервер и его клиент.

    Замыкание на `server`/`client` из `create_app`, а не на модульные `mcp` и
    `backend_client`: `create_app(mcp_server=…)` запускает и останавливает
    `session_manager` **переданного** сервера и закрывает **его** backend-клиент
    (глобальные объекты в этом случае не трогаются). `server.session_manager`
    запускается здесь один раз; вложенное приложение SDK свой lifespan в
    смонтированном виде не исполняет, двойного запуска нет.
    """

    @asynccontextmanager
    async def _lifespan(app: FastAPI):
        session_manager = getattr(server, "session_manager", None)
        try:
            if session_manager is None:
                yield
            else:
                async with session_manager.run():
                    yield
        finally:
            if client is not None:
                await client.aclose()

    return _lifespan


def create_app(
    *,
    agent_token: str | None = None,
    mcp_server: FastMCP | None = None,
) -> FastAPI:
    """Собрать FastAPI-обёртку шлюза.

    `agent_token` — явный токен агента для тестов живого `/mcp`; `None` —
    значение из env (`settings.GATEWAY_AGENT_TOKEN`).
    `mcp_server` — свой MCP-сервер (тесты живого `/mcp` с изолированным
    session manager); `None` — общий `mcp` процесса. Lifespan приложения
    запускает/останавливает `session_manager` именно этого сервера и закрывает
    его backend-клиент (`server.backend_client` из `build_mcp_server`).
    """
    expected_token = (
        settings.GATEWAY_AGENT_TOKEN if agent_token is None else agent_token
    )
    server = mcp if mcp_server is None else mcp_server
    # Свой сервер из `build_mcp_server` несёт собственный клиент backend;
    # у общего `mcp` процесса клиент — модульный `backend_client`.
    if mcp_server is None:
        client: BackendClient | None = backend_client
    else:
        client = getattr(mcp_server, "backend_client", None)
    application = FastAPI(
        title="gip-mcp-gateway",
        version="0.1.0",
        description="MCP-шлюз агентов ГИП-Ассистента (три фиксированных Tool)",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_build_lifespan(server, client),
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
