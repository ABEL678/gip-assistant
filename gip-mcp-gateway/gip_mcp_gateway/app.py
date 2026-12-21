"""FastAPI-обёртка MCP-шлюза: `/healthz` + MCP на `/mcp` под agent-токеном.

- `GET /healthz` — без auth (docker healthcheck), ровно три имени Tool;
- `* /mcp*` — требует `Authorization: Bearer <agent JWT>`: подпись HS256,
  issuer, audience, срок и проектные клеймы проверяются локально (G-B03);
  без/с битым токеном — 401 JSON до обработки MCP;
- проверенный principal и исходный токен кладутся в contextvar текущего
  запроса; backend получает `X-Agent-Token` и сам проверяет отзыв, членство,
  проект, профиль и scope на каждом вызове.
- MCP-приложение (`FastMCP.streamable_http_app()`) монтируется в `/`.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from gip_mcp_gateway import profiles
from gip_mcp_gateway.auth import (
    InvalidAgentTokenError,
    bind_agent,
    verify_agent_token,
)
from gip_mcp_gateway.mcp_server import backend_client, mcp
from gip_mcp_gateway.settings import settings

HEALTH_PATH = "/healthz"
MCP_MOUNT_PATH = "/"
MCP_PROTECTED_PREFIX = "/mcp"


class AgentTokenMiddleware:
    """ASGI-middleware: проверка подписанного agent-токена на `/mcp*`.

    Чистый ASGI (не BaseHTTPMiddleware) — не мешает стримингу MCP и
    сохраняет contextvar в задаче обработки запроса.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        secret: str,
        issuer: str,
        audience: str,
        protected_prefix: str = MCP_PROTECTED_PREFIX,
    ) -> None:
        self._app = app
        self._secret = secret
        self._issuer = issuer
        self._audience = audience
        self._protected_prefix = protected_prefix.rstrip("/")

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        protected = scope["type"] == "http" and _is_protected_path(
            scope.get("path", ""), self._protected_prefix
        )
        if not protected:
            await self._app(scope, receive, send)
            return

        raw_token = _bearer_token(scope.get("headers") or [])
        if raw_token is None:
            await _unauthorized(scope, receive, send)
            return
        try:
            principal = verify_agent_token(
                raw_token,
                self._secret,
                issuer=self._issuer,
                audience=self._audience,
            )
        except InvalidAgentTokenError:
            await _unauthorized(scope, receive, send)
            return

        with bind_agent(principal, raw_token):
            await self._app(scope, receive, send)


async def _unauthorized(scope: Scope, receive: Receive, send: Send) -> None:
    response = JSONResponse({"detail": "Unauthorized"}, status_code=401)
    await response(scope, receive, send)


def _is_protected_path(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _authorization_header(headers: list[tuple[bytes, bytes]]) -> bytes:
    for name, value in headers:
        if name.lower() == b"authorization":
            return value.strip()
    return b""


def _bearer_token(headers: list[tuple[bytes, bytes]]) -> str | None:
    provided = _authorization_header(headers)
    if not provided.startswith(b"Bearer "):
        return None
    try:
        token = provided[len(b"Bearer ") :].decode("ascii")
    except UnicodeDecodeError:
        return None
    return token or None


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


app = FastAPI(
    title="gip-mcp-gateway",
    version="0.2.0",
    description="MCP-шлюз агентов ГИП-Ассистента (три фиксированных Tool)",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=_lifespan,
)

app.add_middleware(
    AgentTokenMiddleware,
    secret=settings.GATEWAY_TOKEN_SECRET,
    issuer=settings.GATEWAY_TOKEN_ISSUER,
    audience=settings.GATEWAY_AGENT_AUDIENCE,
    protected_prefix=MCP_PROTECTED_PREFIX,
)


@app.get(HEALTH_PATH, tags=["system"])
async def healthz() -> dict:
    """Health-check контейнера: статус и фиксированный список Tool."""
    return {"status": "ok", "tools": list(profiles.TOOLS)}


# MCP доступен по `/mcp`: под-приложение SDK содержит маршрут `/mcp`.
app.mount(MCP_MOUNT_PATH, mcp.streamable_http_app())
