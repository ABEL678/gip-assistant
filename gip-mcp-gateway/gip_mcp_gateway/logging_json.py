"""Одна JSON-строка лога на каждый вызов Tool.

Требования (RULES.md §12.5.5, шаг 4.3): видно кто/что/когда/результат, но
значения секретов не логируются — ключи со словами token/secret/password/
authorization маскируются полностью.
"""

import json
import logging
from typing import Any

logger = logging.getLogger("gip_mcp_gateway")

MASK = "***"

_SECRET_KEY_HINTS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "authorization",
    "api_key",
    "apikey",
)

# G-B04: ПД/содержательные поля не пишутся в stdout даже дословно.
_PII_KEY_HINTS: tuple[str, ...] = (
    "title",
    "message",
    "description",
    "comment",
    "text",
    "body",
    "content",
    "email",
    "phone",
    "address",
    "passport",
    "snils",
    "fio",
    "name",
)

_MAX_STRING = 500


def log_call(
    tool: str,
    args: dict[str, Any] | None,
    status: str,
    duration_ms: float,
    request_id: str,
) -> None:
    """Записать один вызов Tool одной JSON-строкой в stdout (через logging)."""
    record = {
        "event": "mcp_tool_call",
        "tool": tool,
        "args": mask_args(args or {}),
        "status": status,
        "duration_ms": round(float(duration_ms), 1),
        "request_id": request_id,
    }
    logger.info(json.dumps(record, ensure_ascii=False, default=str))


def mask_args(value: Any) -> Any:
    """Рекурсивно замаскировать секретные ключи и укоротить длинные строки."""
    if isinstance(value, dict):
        return {
            key: (
                MASK
                if _is_secret_key(str(key)) or _is_pii_key(str(key))
                else mask_args(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [mask_args(item) for item in value]
    if isinstance(value, str) and len(value) > _MAX_STRING:
        return value[:_MAX_STRING] + "…"
    return value


def _is_secret_key(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in _SECRET_KEY_HINTS)


def _is_pii_key(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in _PII_KEY_HINTS)
