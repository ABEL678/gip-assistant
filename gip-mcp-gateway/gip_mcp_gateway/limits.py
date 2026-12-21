"""Квоты и таймауты Tool (G-B04, И8): настраиваемые, fail-closed по превышению.

Квоты — process-local скользящее окно по измерениям «субъект», «проект» и
«(субъект, проект, Tool)». Это осознанно не SLA и не распределённый счётчик:
дубликаты на нескольких репликах gateway ограничиваются консервативно каждой
репликой; durable-журнал фиксирует фактические вызовы. Все значения — env
настройки с разумными дефолтами (см. settings.py).
"""

import json
import time
from collections import deque

from gip_mcp_gateway.settings import settings


class QuotaLimiter:
    """Скользящее окно; атомарно проверяет все измерения до расхода квоты."""

    def __init__(self) -> None:
        self._events: dict[tuple[str, ...], deque[float]] = {}

    def reset(self) -> None:
        self._events.clear()

    def allow(
        self,
        *,
        subject_id: str,
        project_id: str,
        tool: str,
        now: float | None = None,
    ) -> str | None:
        """None — разрешено и квота израсходована; иначе имя превышенного измерения."""
        moment = time.monotonic() if now is None else now
        window = float(settings.GATEWAY_QUOTA_WINDOW_SECONDS)
        if window <= 0:
            return None
        dimensions = [
            (
                "subject",
                ("subject", subject_id),
                int(settings.GATEWAY_QUOTA_PER_SUBJECT),
            ),
            (
                "project",
                ("project", project_id),
                int(settings.GATEWAY_QUOTA_PER_PROJECT),
            ),
            (
                "tool",
                ("tool", subject_id, project_id, tool),
                _tool_limit(tool),
            ),
        ]
        keys: list[tuple[tuple[str, ...], int]] = []
        for name, key, limit in dimensions:
            if limit <= 0:
                continue
            bucket = self._events.setdefault(key, deque())
            cutoff = moment - window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return name
            keys.append((key, limit))
        # Ни одно измерение не превышено — расходуем все сразу.
        for key, _limit in keys:
            self._events[key].append(moment)
        return None


def _tool_limit(tool: str) -> int:
    overrides = _json_dict(settings.GATEWAY_QUOTA_TOOL_OVERRIDES_JSON)
    raw = overrides.get(tool, settings.GATEWAY_QUOTA_PER_TOOL)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(settings.GATEWAY_QUOTA_PER_TOOL)


def tool_timeout(tool: str) -> float:
    """Таймаут выполнения Tool, секунды (точечное JSON-переопределение или общий)."""
    overrides = _json_dict(settings.GATEWAY_TOOL_TIMEOUT_OVERRIDES_JSON)
    raw = overrides.get(tool, settings.GATEWAY_TOOL_TIMEOUT_SECONDS)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = float(settings.GATEWAY_TOOL_TIMEOUT_SECONDS)
    return value if value > 0 else float(settings.GATEWAY_TOOL_TIMEOUT_SECONDS)


def _json_dict(raw: str) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
