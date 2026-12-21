"""Перечисления контура MCP-безопасности (G-B03/G-B04)."""

from enum import StrEnum


class McpSubjectStatus(StrEnum):
    """Статус проектно-привязанного сервисного субъекта."""

    ACTIVE = "active"
    REVOKED = "revoked"


class ToolCallDecision(StrEnum):
    """Решение политики по вызову Tool."""

    ALLOWED = "allowed"
    DENIED = "denied"


class ToolCallStatus(StrEnum):
    """Итог вызова Tool в durable-журнале."""

    ALLOWED = "allowed"
    DENIED = "denied"
    ERROR = "error"
    SUCCESS = "success"
