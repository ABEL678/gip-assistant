"""HTTP-адаптер конструктора агентов СОД (К7) на httpx.

Только транспорт: не пишет БД и журнал. Прямые вызовы СОД мимо
`AgentBuilderPort` запрещены (design §3). Токен уходит только в заголовке
`Authorization`, в логи/ошибки/ответы не попадает.

Правила К7 (`SPINE_CONTRACTS_K7_AGENT_BUILDER.md`, ред. 1.1):
- база: `{SOD_BASE_URL}` (включает `/api/v1`) + `/agent-builder`;
- Bearer-токен, preflight ожидаемых scope по локальной настройке;
- `follow_redirects=False`, таймаут на попытку;
- ретраи только для GET и идемпотентных POST (`runs/` с тем же
  `Idempotency-Key`, `validate/`); создание графа, PUT, cancel/resume не
  повторяются;
- конверт ошибок `{status, code, error, details?, errors?}` → типизированные
  исключения порта.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from backend.src.domain.ports.agent_builder_port import (
    AGENT_BUILDER_SECTION,
    SCOPE_READ,
    SCOPE_RESUME,
    SCOPE_RUN,
    SCOPE_WRITE,
    AgentBuilderAuthError,
    AgentBuilderConflictError,
    AgentBuilderDisabledError,
    AgentBuilderError,
    AgentBuilderEventPage,
    AgentBuilderForbiddenError,
    AgentBuilderGraph,
    AgentBuilderGraphList,
    AgentBuilderNotFoundError,
    AgentBuilderPort,
    AgentBuilderResumeDecision,
    AgentBuilderRun,
    AgentBuilderRunList,
    AgentBuilderRunRequest,
    AgentBuilderTemplateList,
    AgentBuilderTimeoutError,
    AgentBuilderTrace,
    AgentBuilderUnavailableError,
    AgentBuilderValidationError,
    AgentBuilderValidationResult,
)

logger = logging.getLogger(__name__)

_MAX_ERROR_LEN = 500
_MAX_ISSUES = 50

#: Единственные пути СОД, к которым клиент умеет обращаться (whitelist).
_ALLOWED_PATH = re.compile(
    r"^/(?:"
    r"graphs/|graphs/[A-Za-z0-9_-]+/|templates/|validate/|"
    r"runs/|runs/[A-Za-z0-9_-]+/|"
    r"runs/[A-Za-z0-9_-]+/(?:events|trace|cancel|resume)/"
    r")$"
)
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

#: POST-пути, которые безопасно повторять: идемпотентность по природе
#: (`validate/`) или по ключу (`runs/` — тот же `Idempotency-Key`).
_RETRYABLE_POST_PATHS = frozenset({"/runs/", "/validate/"})

def _required_scope(method: str, path: str) -> str:
    """Scope К7 для метода+пути (по шаблону пути)."""
    if path.startswith("/graphs/"):
        return SCOPE_READ if method == "GET" else SCOPE_WRITE
    if path == "/templates/":
        return SCOPE_READ
    if path == "/validate/":
        return SCOPE_WRITE
    if path.startswith("/runs/"):
        if path.endswith("/cancel/"):
            return SCOPE_RUN
        if path.endswith("/resume/"):
            return SCOPE_RESUME
        return SCOPE_RUN if method == "POST" else SCOPE_READ
    return SCOPE_READ


def _allowed_methods(path: str) -> frozenset[str]:
    """Методы, разрешённые для пути К7 (whitelist «метод + путь»)."""
    if path == "/graphs/" or path == "/runs/":
        return frozenset({"GET", "POST"})
    if path == "/templates/" or path.endswith("/events/") or path.endswith(
        "/trace/"
    ):
        return frozenset({"GET"})
    if path == "/validate/" or path.endswith(("/cancel/", "/resume/")):
        return frozenset({"POST"})
    if path.startswith("/graphs/"):
        return frozenset({"GET", "PUT"})
    return frozenset({"GET"})


class AgentBuilderClient(AgentBuilderPort):
    """HTTP-клиент К7: Bearer, preflight scope, ретраи с лимитом."""

    def __init__(
        self,
        *,
        base_url: str,
        api_token: str,
        scopes: set[str] | frozenset[str] | None = None,
        enabled: bool = True,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        backoff_base_seconds: float = 0.5,
        backoff_factor: float = 2.0,
        backoff_max_seconds: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_token = api_token
        self._scopes = frozenset(scopes) if scopes is not None else None
        self._enabled = enabled
        self._timeout = timeout_seconds
        self._max_attempts = max(1, max_attempts)
        self._backoff_base = backoff_base_seconds
        self._backoff_factor = backoff_factor
        self._backoff_max = backoff_max_seconds
        self._transport = transport
        self._sleep = sleep or asyncio.sleep
        self._monotonic = monotonic or time.monotonic

    # ---------- служебное ----------

    def _sanitize(self, text: str) -> str:
        """Убрать токен из текста ошибки и обрезать длину."""
        if self._api_token:
            text = text.replace(self._api_token, "***")
        return text[:_MAX_ERROR_LEN]

    def _check_id(self, value: str, name: str) -> str:
        text = str(value)
        if not _SAFE_ID.match(text):
            raise ValueError(f"недопустимый {name}")
        return text

    def _check_path(self, path: str) -> str:
        if not _ALLOWED_PATH.match(path):
            raise ValueError(f"путь не разрешён: {path!r}")
        return path

    def _backoff(self, attempt_index: int) -> float:
        delay = self._backoff_base * (self._backoff_factor**attempt_index)
        return max(0.0, min(delay, self._backoff_max))

    @staticmethod
    def _parse_body(text: str) -> dict[str, Any]:
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _extract_issues(payload: dict[str, Any]) -> list[Any]:
        """Замечания 422: `details.issues`, `errors`-список или карта ошибок."""
        details = payload.get("details")
        if isinstance(details, dict) and isinstance(details.get("issues"), list):
            return details["issues"][:_MAX_ISSUES]
        errors = payload.get("errors")
        if isinstance(errors, list):
            return errors[:_MAX_ISSUES]
        if isinstance(errors, dict):
            flat: list[dict[str, Any]] = []
            for field_name, messages in errors.items():
                if isinstance(messages, list):
                    for message in messages:
                        flat.append(
                            {"field": str(field_name), "message": str(message)}
                        )
                else:
                    flat.append(
                        {"field": str(field_name), "message": str(messages)}
                    )
            return flat[:_MAX_ISSUES]
        return []

    def _error_from_response(
        self, status_code: int, payload: dict[str, Any]
    ) -> AgentBuilderError:
        code = payload.get("code")
        code = str(code) if isinstance(code, str) and code else None
        details = payload.get("details")
        details = dict(details) if isinstance(details, dict) else {}
        message = payload.get("error") or payload.get("detail") or ""
        message = self._sanitize(
            str(message) or f"HTTP {status_code} от СОД"
        )
        issues = self._extract_issues(payload)
        common: dict[str, Any] = {
            "code": code,
            "details": details,
            "issues": issues,
            "http_status": status_code,
        }
        if status_code == 401:
            return AgentBuilderAuthError(message, **common)
        if status_code == 403:
            return AgentBuilderForbiddenError(message, **common)
        if status_code == 404:
            return AgentBuilderNotFoundError(message, **common)
        if status_code == 409:
            return AgentBuilderConflictError(message, **common)
        if status_code in (400, 422):
            return AgentBuilderValidationError(message, **common)
        if status_code == 429 or status_code >= 500:
            return AgentBuilderUnavailableError(message, **common)
        return AgentBuilderError(message, **common)

    # ---------- транспорт ----------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        path = self._check_path(path)
        if method not in _allowed_methods(path):
            raise ValueError(f"метод {method} не разрешён для пути {path!r}")
        if not self._enabled:
            raise AgentBuilderDisabledError("интеграция конструктора выключена")
        if not self._api_token:
            raise AgentBuilderDisabledError("токен СОД не настроен")
        if self._scopes is not None:
            required = _required_scope(method, path)
            if required not in self._scopes:
                logger.warning(
                    "agent_builder preflight: scope %s не настроен (method=%s)",
                    required,
                    method,
                )
                raise AgentBuilderForbiddenError(
                    f"scope {required} не настроен для сервисного токена",
                    code="scope_not_configured",
                    details={"required_scope": required},
                )

        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        url = f"{self._base_url}{AGENT_BUILDER_SECTION}{path}"
        retryable = method == "GET" or (
            method == "POST" and path in _RETRYABLE_POST_PATHS
        )
        attempts = self._max_attempts if retryable else 1
        last_error: AgentBuilderError | None = None

        for attempt_index in range(attempts):
            if attempt_index:
                await self._sleep(self._backoff(attempt_index - 1))
            started = self._monotonic()
            try:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    timeout=self._timeout,
                    follow_redirects=False,
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        json=json_body,
                        params=params or None,
                        headers=headers,
                    )
            except httpx.TimeoutException as err:
                last_error = AgentBuilderTimeoutError(
                    self._sanitize(f"timeout: {err}")
                )
                logger.warning(
                    "agent_builder timeout method=%s path=%s attempt=%d",
                    method,
                    path,
                    attempt_index + 1,
                )
                continue
            except httpx.HTTPError as err:
                last_error = AgentBuilderUnavailableError(
                    self._sanitize(f"transport: {err}")
                )
                logger.warning(
                    "agent_builder transport error method=%s path=%s attempt=%d",
                    method,
                    path,
                    attempt_index + 1,
                )
                continue

            duration_ms = int((self._monotonic() - started) * 1000)
            logger.info(
                "agent_builder %s %s -> %d (%d ms, attempt %d)",
                method,
                path,
                response.status_code,
                duration_ms,
                attempt_index + 1,
            )
            payload = self._parse_body(response.text)
            if 200 <= response.status_code < 300:
                return response.status_code, payload

            error = self._error_from_response(response.status_code, payload)
            last_error = error
            if (
                response.status_code == 429 or response.status_code >= 500
            ) and attempt_index + 1 < attempts:
                continue
            raise error

        raise last_error or AgentBuilderUnavailableError("СОД недоступен")

    # ---------- графы и шаблоны ----------

    async def list_graphs(self) -> AgentBuilderGraphList:
        status, payload = await self._request("GET", "/graphs/")
        return AgentBuilderGraphList.from_payload(payload, http_status=status)

    async def get_graph(
        self, graph_id: str, version: int | None = None
    ) -> AgentBuilderGraph:
        safe_id = self._check_id(graph_id, "graph_id")
        params = {"version": version} if version is not None else None
        status, payload = await self._request(
            "GET", f"/graphs/{safe_id}/", params=params
        )
        return AgentBuilderGraph.from_payload(payload, http_status=status)

    async def list_templates(self) -> AgentBuilderTemplateList:
        status, payload = await self._request("GET", "/templates/")
        return AgentBuilderTemplateList.from_payload(payload, http_status=status)

    async def create_graph(self, payload: dict[str, Any]) -> AgentBuilderGraph:
        status, result = await self._request("POST", "/graphs/", json_body=payload)
        return AgentBuilderGraph.from_payload(result, http_status=status)

    async def update_graph(
        self, graph_id: str, payload: dict[str, Any]
    ) -> AgentBuilderGraph:
        safe_id = self._check_id(graph_id, "graph_id")
        status, result = await self._request(
            "PUT", f"/graphs/{safe_id}/", json_body=payload
        )
        return AgentBuilderGraph.from_payload(result, http_status=status)

    async def validate_graph(
        self, payload: dict[str, Any]
    ) -> AgentBuilderValidationResult:
        status, result = await self._request("POST", "/validate/", json_body=payload)
        return AgentBuilderValidationResult.from_payload(
            result, http_status=status
        )

    # ---------- запуски ----------

    async def create_run(
        self, request: AgentBuilderRunRequest, idempotency_key: str
    ) -> AgentBuilderRun:
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("Idempotency-Key обязателен для создания запуска")
        if len(idempotency_key) > 100:
            raise ValueError("Idempotency-Key длиннее 100 символов")
        status, result = await self._request(
            "POST",
            "/runs/",
            json_body=request.to_dict(),
            idempotency_key=idempotency_key,
        )
        return AgentBuilderRun.from_payload(result, http_status=status)

    async def list_runs(
        self, status: str | None = None, graph: str | None = None
    ) -> AgentBuilderRunList:
        params: dict[str, Any] = {}
        if status is not None:
            params["status"] = status
        if graph is not None:
            params["graph"] = graph
        status, result = await self._request("GET", "/runs/", params=params or None)
        return AgentBuilderRunList.from_payload(result, http_status=status)

    async def get_run(self, run_id: str) -> AgentBuilderRun:
        safe_id = self._check_id(run_id, "run_id")
        status, result = await self._request("GET", f"/runs/{safe_id}/")
        return AgentBuilderRun.from_payload(result, http_status=status)

    async def list_run_events(
        self, run_id: str, after_seq: int = 0
    ) -> AgentBuilderEventPage:
        safe_id = self._check_id(run_id, "run_id")
        status, result = await self._request(
            "GET",
            f"/runs/{safe_id}/events/",
            params={"after_seq": after_seq},
        )
        return AgentBuilderEventPage.from_payload(result, http_status=status)

    async def get_run_trace(self, run_id: str) -> AgentBuilderTrace:
        safe_id = self._check_id(run_id, "run_id")
        status, result = await self._request("GET", f"/runs/{safe_id}/trace/")
        return AgentBuilderTrace.from_payload(result, http_status=status)

    async def cancel_run(
        self, run_id: str, payload: dict[str, Any] | None = None
    ) -> AgentBuilderRun:
        safe_id = self._check_id(run_id, "run_id")
        status, result = await self._request(
            "POST", f"/runs/{safe_id}/cancel/", json_body=payload or {}
        )
        return AgentBuilderRun.from_payload(result, http_status=status)

    async def resume_run(
        self, run_id: str, payload: dict[str, Any]
    ) -> AgentBuilderRun:
        safe_id = self._check_id(run_id, "run_id")
        status, result = await self._request(
            "POST", f"/runs/{safe_id}/resume/", json_body=payload
        )
        return AgentBuilderRun.from_payload(result, http_status=status)


__all__ = [
    "AgentBuilderClient",
    "AgentBuilderResumeDecision",
    "AgentBuilderRunRequest",
]
