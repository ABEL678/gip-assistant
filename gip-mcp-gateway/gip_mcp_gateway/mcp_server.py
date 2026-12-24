"""MCP-сборка шлюза: FastMCP + ровно три Tool, профиль, квоты, durable-журнал.

Слой `mcp` тонкий: обёртки зовут чистые функции из `tools.py`. До вызова
backend проверяются профиль, scope, привязка `project_id` к субъекту и квота.
Каждый вызов (success/error/denied), включая неизвестный Tool, пишет одну
JSON-строку в stdout (диагностика) и одну запись в durable `tool_call_logs`
через backend-collector (только service-токен; gateway к БД не подключается).
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, Literal
from uuid import UUID, uuid4

from mcp.server.fastmcp import FastMCP

from gip_mcp_gateway import profiles, tools
from gip_mcp_gateway.audit import (
    arguments_metadata,
    safe_code,
    safe_scope_list,
    safe_tool_name,
)
from gip_mcp_gateway.auth import current_agent
from gip_mcp_gateway.backend_client import BackendClient, bind_request_id
from gip_mcp_gateway.limits import QuotaLimiter, tool_timeout
from gip_mcp_gateway.logging_json import log_call
from gip_mcp_gateway.settings import settings

SERVER_NAME = "gip-mcp-gateway"
_audit_logger = logging.getLogger("gip_mcp_gateway")
quota_limiter = QuotaLimiter()
_tool_logged: ContextVar[bool] = ContextVar("gip_mcp_tool_logged", default=False)

_DECISION_ALLOWED = "allowed"
_DECISION_DENIED = "denied"
_STATUS_SUCCESS = "success"
_STATUS_ERROR = "error"
_STATUS_DENIED = "denied"
_DENIAL_CODES = frozenset({401, 403, 404, 429})


class ToolAccessDeniedError(tools.ToolError):
    """Локальный отказ политики gateway (до вызова backend)."""


class ToolTimeoutError(tools.ToolError):
    """Tool не уложился в настроенный таймаут."""


class GatewayFastMCP(FastMCP):
    """FastMCP с перехватом неизвестного Tool до отклонения SDK."""

    def __init__(
        self,
        name: str,
        *,
        backend: BackendClient | None = None,
        default_profile: str | None = None,
        **kwargs: Any,
    ) -> None:
        self._gateway_backend = backend
        self._default_profile = default_profile or settings.GATEWAY_AGENT_PROFILE
        super().__init__(name, **kwargs)

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Any:
        if name not in profiles.ALLOWED_TOOLS:
            await run_unknown_tool(
                name,
                arguments or {},
                self._default_profile,
                self._gateway_backend,
            )
        logged_token = _tool_logged.set(False)
        try:
            return await super().call_tool(name, arguments)
        except Exception as err:
            # Ошибка валидации аргументов SDK происходит до входа в Tool-обёртку
            # (run_tool_call): её тоже фиксируем durable-журналом.
            if not _tool_logged.get():
                await _emit_pre_call_error(
                    self._gateway_backend,
                    name,
                    arguments or {},
                    self._default_profile,
                    err,
                )
            raise
        finally:
            _tool_logged.reset(logged_token)


def build_mcp_server(
    client: BackendClient | None = None,
    profile: str | None = None,
) -> FastMCP:
    """Собрать MCP-сервер с фиксированным набором Tool."""
    backend = client if client is not None else BackendClient.from_settings()
    active_profile = profile or settings.GATEWAY_AGENT_PROFILE

    server = GatewayFastMCP(
        SERVER_NAME, backend=backend, default_profile=active_profile
    )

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
            backend=backend,
        )

    @server.tool()
    async def create_rfi(
        project_id: str,
        title: str,
        rfi_cause_decision_id: str | None = None,
        rfi_cause_goal_id: str | None = None,
        rfi_due_date: str | None = None,
        rfi_state: Literal["open"] | None = None,
        deadline: str | None = None,
        assignee_id: str | None = None,
        is_complex: bool = False,
    ) -> dict[str, Any]:
        """Создать RFI в привязанном проекте (единственная бизнес-мутация агента).

        rfi_state необязателен и допускает только "open" (None → open):
        создать RFI сразу escalated/closed/answered/registered/sent агент не
        может — иное значение отклоняется схемой Tool до обращения к backend.
        """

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
            backend=backend,
        )

    @server.tool()
    async def send_notification(
        project_id: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        message: str = "",
    ) -> dict[str, Any]:
        """Записать уведомление агента в журнал своего проекта (action="notify")."""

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
            backend=backend,
        )

    return server


async def run_tool_call(
    tool: str,
    args: dict[str, Any],
    profile: str,
    handler: Callable[[], Awaitable[Any]],
    *,
    backend: BackendClient | None = None,
) -> Any:
    """Выполнить Tool: профиль/scope/проект/квота/таймаут, stdout и durable-журнал."""
    started = time.perf_counter()
    request_id = uuid4().hex
    _tool_logged.set(True)
    context = current_agent()
    effective_profile = (
        context.principal.profile if context is not None else profile
    )
    required_scope: str | None = None
    decision = _DECISION_ALLOWED
    status = _STATUS_ERROR
    error_code: str | None = None
    reason: str | None = None
    try:
        profiles.ensure_tool_allowed(tool, effective_profile)
        required_scope = _required_scope(tool, args)
        if context is not None:
            _check_scopes(context, required_scope)
            _check_project_binding(context, args)
            exceeded = quota_limiter.allow(
                subject_id=str(context.principal.subject_id),
                project_id=str(context.principal.project_id),
                tool=tool,
            )
            if exceeded is not None:
                raise _deny(
                    "quota_exceeded",
                    f"quota_exceeded:{exceeded}",
                    f"quota exceeded: {exceeded}",
                )
        timeout = tool_timeout(tool)
        with bind_request_id(request_id):
            result = await asyncio.wait_for(handler(), timeout=timeout)
    except profiles.UnknownToolError as err:
        decision, status = _DECISION_DENIED, _STATUS_DENIED
        error_code, reason = "unknown_tool", "tool_not_registered"
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", err,
        )
    except profiles.ToolNotAllowedError as err:
        decision, status = _DECISION_DENIED, _STATUS_DENIED
        error_code, reason = "tool_not_allowed", "tool_not_allowed_for_profile"
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", err,
        )
    except profiles.UnknownProfileError as err:
        decision, status = _DECISION_DENIED, _STATUS_DENIED
        error_code, reason = "unknown_profile", "profile_not_registered"
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", err,
        )
    except ToolAccessDeniedError as err:
        decision, status = _DECISION_DENIED, _STATUS_DENIED
        error_code = getattr(err, "error_code", "policy_denied")
        reason = getattr(err, "reason", "policy_denied")
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", err,
        )
    except TimeoutError as err:
        status = _STATUS_ERROR
        error_code, reason = "timeout", "tool_timeout"
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", ToolTimeoutError("tool timeout"),
        )
    except Exception as err:  # noqa: BLE001 - журналируем и пробрасываем
        code = getattr(err, "status_code", None)
        if isinstance(err, tools.ToolError) and code in _DENIAL_CODES:
            decision, status = _DECISION_DENIED, _STATUS_DENIED
            error_code, reason = f"backend_{code}", "backend_denied"
        else:
            status = _STATUS_ERROR
            error_code = safe_code(type(err).__name__, default="error")
            reason = "tool_failed" if not isinstance(err, tools.ToolError) else "tool_error"
        await _finish_failure(
            backend, context, tool, args, effective_profile, required_scope,
            decision, status, error_code, reason, started, request_id,
            f"error: {type(err).__name__}", err,
        )

    duration_ms = _elapsed_ms(started)
    log_call(tool, args, "ok", duration_ms, request_id)
    await _emit_durable(
        backend,
        context,
        tool,
        args,
        effective_profile,
        required_scope,
        _DECISION_ALLOWED,
        _STATUS_SUCCESS,
        error_code,
        reason,
        duration_ms,
        request_id,
    )
    return result


async def run_unknown_tool(
    tool: str,
    args: dict[str, Any],
    profile: str,
    backend: BackendClient | None,
) -> None:
    """Перехватить неизвестный Tool до SDK: stdout + durable denied, затем ошибка."""
    started = time.perf_counter()
    request_id = uuid4().hex
    context = current_agent()
    effective_profile = context.principal.profile if context is not None else profile
    duration_ms = _elapsed_ms(started)
    log_call(
        safe_tool_name(tool),
        args,
        "error: UnknownToolError",
        duration_ms,
        request_id,
    )
    await _emit_durable(
        backend,
        context,
        tool,
        args,
        effective_profile,
        None,
        _DECISION_DENIED,
        _STATUS_DENIED,
        "unknown_tool",
        "tool_not_registered",
        duration_ms,
        request_id,
    )
    raise profiles.UnknownToolError(
        f"Tool {str(tool)[:100]!r} не входит в реестр"
    )


async def _emit_pre_call_error(
    backend: BackendClient | None,
    tool: str,
    args: dict[str, Any],
    profile: str,
    err: Exception,
) -> None:
    """Ошибка до run_tool_call (например, валидация аргументов SDK)."""
    started = time.perf_counter()
    request_id = uuid4().hex
    context = current_agent()
    effective_profile = context.principal.profile if context is not None else profile
    duration_ms = _elapsed_ms(started)
    log_call(tool, args, f"error: {type(err).__name__}", duration_ms, request_id)
    await _emit_durable(
        backend,
        context,
        tool,
        args,
        effective_profile,
        None,
        _DECISION_ALLOWED,
        _STATUS_ERROR,
        "invalid_arguments",
        "sdk_validation_error",
        duration_ms,
        request_id,
    )


# ---------- policy helpers ----------


def _required_scope(tool: str, args: dict[str, Any]) -> str | None:
    scopes = profiles.required_scopes(tool, args)
    return ",".join(scopes) if scopes else None


def _check_scopes(context, required_scope: str | None) -> None:
    if not required_scope:
        return
    for scope in required_scope.split(","):
        if scope not in context.principal.scopes:
            raise _deny(
                "scope_required", f"scope_required:{scope}",
                f"scope required: {scope}",
            )


def _check_project_binding(context, args: dict[str, Any]) -> None:
    raw = args.get("project_id")
    if raw is None or raw == "":
        raise _deny("project_required", "project_id_required", "project_id required")
    try:
        requested = UUID(str(raw))
    except (ValueError, TypeError, AttributeError):
        raise _deny(
            "project_not_bound", "project_id_invalid", "project_id is not bound"
        ) from None
    if requested != context.principal.project_id:
        raise _deny(
            "project_not_bound", "project_not_bound", "project is not bound to subject"
        )


def _deny(error_code: str, reason: str, message: str) -> ToolAccessDeniedError:
    err = ToolAccessDeniedError(message)
    err.error_code = error_code
    err.reason = safe_code(reason, limit=128, default="policy_denied")
    return err


async def _finish_failure(
    backend: BackendClient | None,
    context,
    tool: str,
    args: dict[str, Any],
    profile: str,
    required_scope: str | None,
    decision: str,
    status: str,
    error_code: str | None,
    reason: str | None,
    started: float,
    request_id: str,
    log_status: str,
    err: Exception,
) -> None:
    duration_ms = _elapsed_ms(started)
    log_call(safe_tool_name(tool), args, log_status, duration_ms, request_id)
    await _emit_durable(
        backend,
        context,
        tool,
        args,
        profile,
        required_scope,
        decision,
        status,
        error_code,
        reason,
        duration_ms,
        request_id,
    )
    raise err


# ---------- durable journal ----------


async def _emit_durable(
    backend: BackendClient | None,
    context,
    tool: str,
    args: dict[str, Any],
    profile: str,
    required_scope: str | None,
    decision: str,
    status: str,
    error_code: str | None,
    reason: str | None,
    duration_ms: float,
    request_id: str,
) -> None:
    # Durable-журнал доступен только в реальном HTTP-контексте MCP (или в
    # тесте с bind_agent) и при переданном клиенте backend.
    if backend is None or context is None:
        return
    payload = build_audit_payload(
        context,
        tool,
        args,
        profile,
        required_scope,
        decision,
        status,
        error_code,
        reason,
        duration_ms,
        request_id,
    )
    try:
        await backend.record_tool_call(payload)
    except Exception as audit_err:  # noqa: BLE001 - не маскируем исходный результат
        _audit_logger.warning(
            json.dumps(
                {
                    "event": "mcp_audit_write_failed",
                    "request_id": request_id,
                    "tool": safe_tool_name(tool),
                    "error": type(audit_err).__name__,
                },
                ensure_ascii=False,
            )
        )


def build_audit_payload(
    context,
    tool: str,
    args: dict[str, Any],
    profile: str,
    required_scope: str | None,
    decision: str,
    status: str,
    error_code: str | None,
    reason: str | None,
    duration_ms: float,
    request_id: str,
) -> dict[str, Any]:
    """Собрать тело collector: только метаданные, без значений аргументов."""
    arg_bytes, arg_hash, arg_summary = arguments_metadata(args)
    scopes = [
        scope
        for scope in sorted(context.principal.scopes)
        if safe_code(scope, limit=64, default="") == scope
    ]
    return {
        "request_id": request_id,
        "correlation_id": request_id,
        "subject_id": str(context.principal.subject_id),
        "subject_name": None,
        "token_jti": str(context.principal.jti),
        "project_id": str(context.principal.project_id),
        "profile": safe_code(profile, limit=50, default="invalid_profile"),
        "tool": safe_tool_name(tool),
        "scopes": scopes,
        "required_scope": (
            safe_scope_list(required_scope, limit=64)
            if required_scope else None
        ),
        "decision": decision,
        "status": status,
        "duration_ms": max(0, round(duration_ms)),
        "argument_bytes": arg_bytes,
        "argument_hash": arg_hash,
        "argument_summary": arg_summary,
        "error_code": (
            safe_code(error_code, limit=64, default="error")
            if error_code else None
        ),
        "reason": (
            safe_code(reason, limit=255, default="unknown")
            if reason else None
        ),
    }


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


# Клиент backend — один на процесс; закрывается в lifespan приложения (`app.py`).
backend_client = BackendClient.from_settings()

# Готовый сервер приложения (клиент backend — общий `backend_client`).
mcp = build_mcp_server(client=backend_client)
