"""Безопасная сводка аргументов Tool для durable-журнала (G-B04).

В журнал не попадают значения аргументов: только тип, длина и SHA-256.
Имена незнакомых полей заменяются на `arg_N`, чтобы через ключ нельзя было
передать ПД/секрет. Сырые `title`/`message`/текст RFI не сохраняются.
"""

import hashlib
import json
from typing import Any

# Известные имена аргументов трёх Tool — только они попадают в сводку как есть.
_SAFE_ARG_KEYS = frozenset(
    {
        "project_id",
        "include_log",
        "title",
        "rfi_cause_decision_id",
        "rfi_cause_goal_id",
        "rfi_due_date",
        "rfi_state",
        "deadline",
        "assignee_id",
        "is_complex",
        "entity_type",
        "entity_id",
        "message",
    }
)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def safe_tool_name(tool: object) -> str:
    """Имя Tool для журнала: только безопасный алфавит, иначе `invalid_tool`."""
    text = str(tool) if isinstance(tool, str) else ""
    if text and len(text) <= 100 and _safe_code(text):
        return text
    return "invalid_tool"


def safe_code(value: object, *, limit: int = 64, default: str = "unknown") -> str:
    """Машинный код без пробелов/знаков препинания (не текст ошибки)."""
    text = str(value) if value is not None else ""
    if text and len(text) <= limit and _safe_code(text):
        return text
    return default


def _safe_code(text: str) -> bool:
    return all(ch.isalnum() or ch in "_.:-" for ch in text)


def safe_scope_list(value: object, *, limit: int = 64) -> str | None:
    """Scope-список ``a,b`` (G-B12): каждый элемент — безопасный код.

    ``required_scope`` для read_rfi_remarks(include_log=True) — два scope
    через запятую. Каждый элемент проверяется тем же алфавитом, что и
    одиночный scope; при любом небезопасном элементе — ``None``.
    """
    text = str(value) if value is not None else ""
    if not text:
        return None
    parts = text.split(",")
    if any(not part or len(part) > 64 or not _safe_code(part) for part in parts):
        return None
    cleaned = ",".join(parts)
    return cleaned if len(cleaned) <= limit else None


def canonical_args(args: dict[str, Any] | None) -> bytes:
    return json.dumps(
        args or {},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def summarize_args(args: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Сводка по каждому аргументу: type/length/sha256, без значений."""
    summary: dict[str, dict[str, Any]] = {}
    for index, (raw_key, value) in enumerate((args or {}).items()):
        key = raw_key if raw_key in _SAFE_ARG_KEYS else f"arg_{index}"
        item: dict[str, Any] = {"type": type(value).__name__}
        if value is None:
            item["length"] = 0
        elif isinstance(value, str):
            item["length"] = len(value)
            item["sha256"] = sha256_text(value)
        elif isinstance(value, (dict, list, tuple, set)):
            encoded = json.dumps(
                value, ensure_ascii=False, sort_keys=True, default=str
            )
            item["length"] = len(encoded)
            item["sha256"] = sha256_text(encoded)
        else:
            item["length"] = len(str(value))
        summary[str(key)] = item
    return summary


def arguments_metadata(
    args: dict[str, Any] | None,
) -> tuple[int, str, dict[str, dict[str, Any]]]:
    """(объём в байтах, sha256 канонического JSON, безопасная сводка)."""
    raw = canonical_args(args)
    return len(raw), hashlib.sha256(raw).hexdigest(), summarize_args(args)
