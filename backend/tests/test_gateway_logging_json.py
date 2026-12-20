"""R2, MINOR-9: `mask_args`/`log_call` ограничивают `args` любого вызова Tool.

Аргументы неизвестного Tool приходят от клиента и логируются как есть (после
маскирования секретов). Без пределов один вызов с огромным списком, глубокой
вложенностью или длинными строками раздувал JSON-строку лога либо ронял
`mask_args` в `RecursionError`. Здесь проверяются пределы: глубина, число
элементов в контейнерах, длина строки, общий размер сериализации, а также
сохранение маскирования секретных ключей и валидность/стабильность JSON.
"""

from __future__ import annotations

import json
import logging

from gip_mcp_gateway.logging_json import (
    MASK,
    MAX_ARGS_BYTES,
    MAX_DEPTH,
    MAX_ITEMS,
    MAX_STRING,
    TRUNCATED,
    log_call,
    mask_args,
)


def _max_depth(value, depth: int = 0) -> int:
    """Фактическая глубина вложенности контейнеров после маскирования."""
    if isinstance(value, dict):
        return max(
            (_max_depth(item, depth + 1) for item in value.values()),
            default=depth,
        )
    if isinstance(value, list):
        return max(
            (_max_depth(item, depth + 1) for item in value),
            default=depth,
        )
    return depth


def _args_size(args) -> int:
    return len(json.dumps(args, ensure_ascii=False, default=str).encode("utf-8"))


def test_large_list_is_capped_by_items_and_total_size():
    """Список из 20 000 элементов режется по MAX_ITEMS и помечается."""
    huge = [f"item-{index}" for index in range(20_000)]

    masked = mask_args({"rows": huge})

    assert isinstance(masked, dict)
    rows = masked["rows"]
    assert isinstance(rows, list)
    assert len(rows) == MAX_ITEMS + 1
    assert rows[:MAX_ITEMS] == huge[:MAX_ITEMS]
    assert rows[-1] == TRUNCATED
    assert _args_size(masked) <= MAX_ARGS_BYTES


def test_large_dict_is_capped_by_items():
    """Словарь из 500 ключей режется по MAX_ITEMS; лишние не попадают в лог."""
    huge = {f"key-{index}": index for index in range(500)}

    masked = mask_args(huge)

    assert len(masked) == MAX_ITEMS + 1
    assert masked[TRUNCATED] == TRUNCATED
    assert "key-499" not in masked
    assert _args_size(masked) <= MAX_ARGS_BYTES


def test_deep_nesting_does_not_recurse_and_is_marked():
    """Вложенность в 200 уровней не даёт RecursionError и обрезается."""
    nested: dict = {"leaf": "value"}
    for _ in range(200):
        nested = {"next": nested}

    masked = mask_args(nested)

    assert _max_depth(masked) <= MAX_DEPTH + 1
    assert TRUNCATED in json.dumps(masked, ensure_ascii=False)
    # JSON валиден и стабилен при повторной сериализации.
    text = json.dumps(masked, ensure_ascii=False, default=str)
    assert json.loads(text) == masked
    assert json.dumps(masked, ensure_ascii=False, default=str) == text


def test_long_strings_are_clipped():
    masked = mask_args({"message": "я" * (MAX_STRING * 3)})

    assert len(masked["message"]) == MAX_STRING + 1
    assert masked["message"].endswith("…")
    assert _args_size(masked) <= MAX_ARGS_BYTES


def test_secret_keys_are_masked_recursively_and_never_logged():
    """Секретные ключи маскируются на любой глубине, включая списки."""
    args = {
        "service_token": "top-secret-value",
        "nested": {
            "Authorization": "Bearer very-secret",
            "db_password": "p@ssw0rd",
            "items": [
                {"api_key": "key-123", "apikey": "key-456", "ok": "visible"},
                {"my_secret": "hidden", "clientSecret": "hidden-2"},
            ],
        },
        "message": "обычное тело",
    }

    masked = mask_args(args)

    assert masked["service_token"] == MASK
    nested = masked["nested"]
    assert nested["Authorization"] == MASK
    assert nested["db_password"] == MASK
    assert nested["items"][0]["api_key"] == MASK
    assert nested["items"][0]["apikey"] == MASK
    assert nested["items"][1]["my_secret"] == MASK
    assert nested["items"][1]["clientSecret"] == MASK
    assert nested["items"][0]["ok"] == "visible"
    assert masked["message"] == "обычное тело"

    text = json.dumps(masked, ensure_ascii=False, default=str)
    for secret in (
        "top-secret-value",
        "very-secret",
        "p@ssw0rd",
        "key-123",
        "key-456",
        "hidden",
        "hidden-2",
    ):
        assert secret not in text


def test_many_large_values_fall_back_to_bounded_truncated_preview():
    """Много коротких строк, влезающих по отдельности, но не целиком в лимит."""
    args = {f"k{index:03d}": "z" * MAX_STRING for index in range(MAX_ITEMS)}
    masked = mask_args(args)
    # 50 строк по 500+ символов не влезают в 4096 байт — превью с пометкой.
    assert isinstance(masked, dict)
    assert set(masked) == {"truncated"}
    assert isinstance(masked["truncated"], str)
    assert masked["truncated"].endswith(TRUNCATED)
    assert _args_size(masked) <= MAX_ARGS_BYTES


def test_node_budget_stops_wide_branching():
    """50×50×50 элементов не обходятся целиком: общий бюджет узлов."""
    wide = [
        [[f"v-{i}-{j}-{k}" for k in range(50)] for j in range(50)]
        for i in range(50)
    ]

    masked = mask_args({"wide": wide})

    assert _args_size(masked) <= MAX_ARGS_BYTES
    assert TRUNCATED in json.dumps(masked, ensure_ascii=False)


def test_log_call_emits_one_valid_stable_json_line(caplog):
    """log_call: одна JSON-строка, args в пределах лимита, секреты скрыты."""
    caplog.set_level(logging.INFO, logger="gip_mcp_gateway")

    args = {
        "list": [f"x{index}" for index in range(10_000)],
        "password": "never-in-log",
    }
    log_call("unknown_tool", args, "rejected: unknown_tool", 1.25, "req-1")
    log_call("unknown_tool", args, "rejected: unknown_tool", 1.25, "req-1")

    records = [r for r in caplog.records if r.name == "gip_mcp_gateway"]
    assert len(records) == 2
    first = records[0].getMessage()
    second = records[1].getMessage()
    assert first == second  # детерминированная сериализация
    assert "\n" not in first
    payload = json.loads(first)
    assert payload["args"]["password"] == MASK
    assert "never-in-log" not in first
    assert _args_size(payload["args"]) <= MAX_ARGS_BYTES
    assert payload["tool"] == "unknown_tool"
    assert payload["status"] == "rejected: unknown_tool"
