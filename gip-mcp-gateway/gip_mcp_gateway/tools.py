"""Ядро трёх Tool (чистые async-функции, без импорта mcp).

Каждая функция — тонкий маппинг аргументов MCP в HTTP-вызов backend через
`BackendClient`. Бизнес-логики здесь нет: права, проекция и мутации — на
стороне backend. Валидация входа (UUID) выполняется до обращения к backend.
"""

from typing import Any
from uuid import UUID

from gip_mcp_gateway.backend_client import BackendClient, BackendError

# Сколько последних записей журнала отдаёт read_rfi_remarks(include_log=True).
LOG_LIMIT = 20


class ToolInputError(ValueError):
    """Невалидный вход Tool: backend не вызывался."""


class ToolError(RuntimeError):
    """Ошибка выполнения Tool после обращения к backend."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


async def read_rfi_remarks(
    client: BackendClient,
    project_id: str,
    include_log: bool = False,
) -> dict[str, Any]:
    """Просроченные RFI проекта и (по флагу) последние записи журнала."""
    normalized_id = _as_uuid(project_id, "project_id")

    result: dict[str, Any] = {
        "overdue": await _call(
            client.list_overdue(normalized_id), "rfis/overdue"
        )
    }
    if include_log:
        result["log"] = await _call(
            client.list_agent_log(normalized_id, LOG_LIMIT), "agent-log"
        )
    return result


async def create_rfi(
    client: BackendClient,
    project_id: str,
    title: str,
    rfi_cause_decision_id: str | None = None,
    rfi_cause_goal_id: str | None = None,
    rfi_due_date: str | None = None,
    rfi_state: str | None = None,
    deadline: str | None = None,
    assignee_id: str | None = None,
    is_complex: bool = False,
) -> dict[str, Any]:
    """Создать RFI: тело 1:1 с полями `RfiCreate` backend (+ `project_id`)."""
    payload: dict[str, Any] = {
        "project_id": _as_uuid(project_id, "project_id"),
        "title": title,
        "rfi_cause_decision_id": _as_optional_uuid(
            rfi_cause_decision_id, "rfi_cause_decision_id"
        ),
        "rfi_cause_goal_id": _as_optional_uuid(
            rfi_cause_goal_id, "rfi_cause_goal_id"
        ),
        "rfi_due_date": rfi_due_date,
        "rfi_state": rfi_state,
        "deadline": deadline,
        "assignee_id": _as_optional_uuid(assignee_id, "assignee_id"),
        "is_complex": bool(is_complex) if is_complex is not None else False,
    }
    return await _call(client.create_rfi(payload), "rfis")


async def send_notification(
    client: BackendClient,
    project_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    message: str = "",
) -> dict[str, Any]:
    """Записать уведомление агента в журнал (AgentLog, action="notify").

    Внешней доставки нет (решение владельца 09.12.2026): backend пишет
    `AgentLog` и возвращает запись.
    """
    payload: dict[str, Any] = {
        "project_id": _as_optional_uuid(project_id, "project_id"),
        "entity_type": entity_type,
        "entity_id": _as_optional_uuid(entity_id, "entity_id"),
        "message": message,
    }
    return await _call(client.write_agent_log(payload), "agent-log")


# ---------- helpers ----------


def _as_uuid(value: str, field: str) -> str:
    """Проверить строку как UUID и вернуть каноничное представление."""
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as err:
        raise ToolInputError(
            f"{field}: ожидается UUID в строке, получено {value!r}"
        ) from err


def _as_optional_uuid(value: str | None, field: str) -> str | None:
    if value is None or value == "":
        return None
    return _as_uuid(value, field)


async def _call(awaitable, endpoint: str) -> Any:
    """Дождаться ответа backend и превратить `BackendError` в `ToolError`."""
    try:
        return await awaitable
    except BackendError as err:
        raise _tool_error(err, endpoint) from None


def _tool_error(err: BackendError, endpoint: str) -> ToolError:
    # 409 — конфликт: повторов не делаем (идемпотентность не гарантируется).
    if err.status == 409:
        return ToolError(f"conflict: {err.detail}", status_code=409)
    return ToolError(
        f"{endpoint}: backend error {err.status}: {err.detail}",
        status_code=err.status,
    )
