"""Поле data вводной (Premise) с владельцем (DOMAIN.md §3.4.1)."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PremiseDataField:
    """Поле data вводной с владельцем.

    Если owner не указан — это «нет данных» (нельзя проверить).
    """

    value: Any
    owner: str | None = None
    source: str | None = None
