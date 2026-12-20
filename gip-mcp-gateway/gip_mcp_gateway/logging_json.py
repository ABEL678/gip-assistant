"""Одна JSON-строка лога на каждый вызов Tool.

Требования (RULES.md §12.5.5, шаг 4.3): видно кто/что/когда/результат, но
значения секретов не логируются — ключи со словами token/secret/password/
authorization маскируются полностью.

Аргументы приходят от клиента (в т.ч. неизвестного Tool), поэтому
`mask_args` ограничивает глубину, число элементов в контейнерах, длину строк
и общий размер сериализованных `args` (R2, MINOR-9).
"""

import json
import logging
from typing import Any

logger = logging.getLogger("gip_mcp_gateway")

MASK = "***"

#: Пометка обрезанного значения/контейнера.
TRUNCATED = "…(truncated)"

#: Пределы для аргументов одного вызова Tool (защита лога от раздувания).
MAX_DEPTH = 6
MAX_ITEMS = 50
MAX_STRING = 500
MAX_ARGS_BYTES = 4096
#: Общий бюджет узлов обхода: 50^6 коротких элементов не должны съесть CPU.
MAX_NODES = 256

_SECRET_KEY_HINTS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "authorization",
    "api_key",
    "apikey",
)

_MAX_TOOL_NAME = 200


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
        # Имя Tool приходит от клиента: неизвестное имя может быть сколь угодно
        # длинным — в лог оно попадает укороченным (значения аргументов режет
        # `mask_args`).
        "tool": str(tool)[:_MAX_TOOL_NAME],
        "args": mask_args(args or {}),
        "status": status,
        "duration_ms": round(float(duration_ms), 1),
        "request_id": request_id,
    }
    logger.info(json.dumps(record, ensure_ascii=False, default=str))


class _MaskState:
    """Счётчик обойдённых узлов — общий бюджет на один вызов `mask_args`."""

    __slots__ = ("nodes",)

    def __init__(self) -> None:
        self.nodes = 0


def mask_args(value: Any) -> Any:
    """Замаскировать секретные ключи и ограничить размер аргументов.

    Пределы: глубина ``MAX_DEPTH``, до ``MAX_ITEMS`` элементов в словаре/списке,
    строка ``MAX_STRING`` символов, не более ``MAX_NODES`` узлов обхода.
    Обрезанные места помечаются ``TRUNCATED``. Если сериализованный результат
    всё равно больше ``MAX_ARGS_BYTES``, возвращается словарь с усечённым
    превью (уже замаскированным) и той же пометкой.
    """
    state = _MaskState()
    masked = _mask(value, 0, state)
    serialized = json.dumps(masked, ensure_ascii=False, default=str)
    if len(serialized.encode("utf-8")) <= MAX_ARGS_BYTES:
        return masked
    return _shrink_to_budget(serialized)


def _mask(value: Any, depth: int, state: _MaskState) -> Any:
    if depth > MAX_DEPTH or state.nodes >= MAX_NODES:
        return TRUNCATED
    state.nodes += 1
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= MAX_ITEMS or state.nodes >= MAX_NODES:
                result[TRUNCATED] = TRUNCATED
                break
            key_str = str(key)
            if _is_secret_key(key_str):
                # Значение секретного ключа не обходим вовсе — только маска.
                result[_clip_key(key_str)] = MASK
            else:
                result[_clip_key(key_str)] = _mask(item, depth + 1, state)
        return result
    if isinstance(value, (list, tuple)):
        result_list: list[Any] = []
        for index, item in enumerate(value):
            if index >= MAX_ITEMS or state.nodes >= MAX_NODES:
                result_list.append(TRUNCATED)
                break
            result_list.append(_mask(item, depth + 1, state))
        return result_list
    if isinstance(value, str) and len(value) > MAX_STRING:
        return value[:MAX_STRING] + "…"
    return value


def _clip_key(key: str) -> str:
    if len(key) > MAX_STRING:
        return key[:MAX_STRING] + "…"
    return key


def _shrink_to_budget(serialized: str) -> dict[str, str]:
    """Усечь уже замаскированную сериализацию до `MAX_ARGS_BYTES` (UTF-8).

    Двоичный поиск длины превью: `json.dumps` строки монотонно растёт с её
    длиной, поэтому результат детерминирован и гарантированно влезает в
    бюджет (даже с учётом экранирования кавычек).
    """
    low, high = 0, len(serialized)
    while low < high:
        middle = (low + high + 1) // 2
        candidate = {"truncated": serialized[:middle] + TRUNCATED}
        size = len(
            json.dumps(candidate, ensure_ascii=False, default=str).encode("utf-8")
        )
        if size <= MAX_ARGS_BYTES:
            low = middle
        else:
            high = middle - 1
    return {"truncated": serialized[:low] + TRUNCATED}


def _is_secret_key(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in _SECRET_KEY_HINTS)
