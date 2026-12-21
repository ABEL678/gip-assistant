"""HTTP-клиент gateway → backend (единственный канал доступа к данным).

Особенности:
- сервисный токен подставляется в заголовок `Authorization` на каждый запрос;
- токен не попадает ни в тексты исключений, ни в логи;
- 4xx/5xx backend → `BackendError(status, detail)`;
- конструктор принимает готовый `httpx.AsyncClient` (dependency injection для
  тестов на `httpx.MockTransport`).
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

_OVERDUE_PATH = "/api/agent-gateway/rfis/overdue"
_AGENT_LOG_PATH = "/api/agent-gateway/agent-log"
_RFIS_PATH = "/api/agent-gateway/rfis"
_TOOL_CALLS_PATH = "/api/agent-gateway/tool-calls"

_DETAIL_LIMIT = 300

_current_request_id: ContextVar[str | None] = ContextVar(
    "gip_mcp_request_id", default=None
)


@contextmanager
def bind_request_id(request_id: str):
    """Пробросить request_id в заголовок X-Request-Id для корреляции."""
    token = _current_request_id.set(request_id)
    try:
        yield
    finally:
        _current_request_id.reset(token)


class BackendError(Exception):
    """Ошибка обращения к backend (`status=0` — сеть/таймаут)."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"backend error {status}: {detail}")
        self.status = status
        self.detail = detail


class BackendClient:
    """Тонкий async-клиент сервисной поверхности backend."""

    def __init__(
        self,
        base_url: str,
        service_token: str,
        timeout: float = 10.0,
        *,
        client: httpx.AsyncClient | None = None,
        agent_token: str | None = None,
    ) -> None:
        self._service_token = service_token
        self._agent_token = agent_token
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            self._client = httpx.AsyncClient(
                base_url=base_url, timeout=timeout
            )

    @classmethod
    def from_settings(cls) -> BackendClient:
        """Собрать клиент из env-настроек gateway."""
        from gip_mcp_gateway.settings import settings

        return cls(
            base_url=settings.BACKEND_BASE_URL,
            service_token=settings.GATEWAY_SERVICE_TOKEN,
            timeout=settings.REQUEST_TIMEOUT,
        )

    async def aclose(self) -> None:
        """Закрыть собственный HTTP-клиент (инъектированный не закрываем)."""
        if self._owns_client:
            await self._client.aclose()

    # ---------- Tool-операции ----------

    async def list_overdue(self, project_id: str) -> list[dict[str, Any]]:
        """`GET /api/agent-gateway/rfis/overdue` (scope rfi:read)."""
        return await self._request(
            "GET", _OVERDUE_PATH, params={"project_id": project_id}
        )

    async def list_agent_log(
        self,
        project_id: str | None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """`GET /api/agent-gateway/agent-log` (scope agentlog:read)."""
        params: dict[str, Any] = {"limit": limit}
        if project_id is not None:
            params["project_id"] = project_id
        return await self._request("GET", _AGENT_LOG_PATH, params=params)

    async def create_rfi(self, payload: dict[str, Any]) -> dict[str, Any]:
        """`POST /api/agent-gateway/rfis` (scope rfi:write)."""
        return await self._request("POST", _RFIS_PATH, json=payload)

    async def write_agent_log(
        self, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """`POST /api/agent-gateway/agent-log` (scope agentlog:write)."""
        return await self._request("POST", _AGENT_LOG_PATH, json=payload)

    async def record_tool_call(self, payload: dict[str, Any]) -> Any:
        """`POST /api/agent-gateway/tool-calls` — durable-журнал (audit:write).

        Использует только service-токен: запись должна проходить и для
        отклонённого/отозванного agent-токена.
        """
        return await self._request(
            "POST", _TOOL_CALLS_PATH, json=payload, include_agent=False
        )

    # ---------- Транспорт ----------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        include_agent: bool = True,
        **kwargs: Any,
    ) -> Any:
        headers: dict[str, str] = {}
        if self._service_token:
            headers["Authorization"] = f"Bearer {self._service_token}"
        if include_agent:
            agent_token = self._agent_token
            if agent_token is None:
                from gip_mcp_gateway.auth import current_agent

                context = current_agent()
                agent_token = context.raw_token if context is not None else None
            if agent_token:
                headers["X-Agent-Token"] = agent_token
        request_id = _current_request_id.get()
        if request_id:
            headers["X-Request-Id"] = request_id
        try:
            response = await self._client.request(
                method, path, headers=headers, **kwargs
            )
        except httpx.HTTPError as err:
            # `from None`: цепочка httpx-исключения содержит request/headers.
            raise BackendError(
                0, f"backend unavailable ({type(err).__name__})"
            ) from None

        if response.status_code >= 400:
            raise BackendError(
                response.status_code, _response_detail(response)
            )
        return response.json()


def _response_detail(response: httpx.Response) -> str:
    """Короткое описание ошибки backend без тел запросов и заголовков."""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and payload.get("detail") is not None:
        return str(payload["detail"])[:_DETAIL_LIMIT]
    return response.text[:_DETAIL_LIMIT]
