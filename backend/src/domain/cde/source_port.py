"""Порт SourceAdapter (CDE-tracker) — единый интерфейс источников данных РД.

Реализации: VitroSharePointAdapter (legacy, Витрокад/SharePoint, read-only) и
StreamCadAdapter (целевой, СОД «Стрим-кад»). Выбор — конфигурацией, домен
не зависит от источника. Данные — снимки сущностей Витрокада (листы, замечания,
комплекты) плюс признак незащищённого соединения для журнала синхронизации.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class SourceSnapshot:
    """Снимок данных источника: листы, замечания, комплекты."""

    sheets: list[dict[str, Any]] = field(default_factory=list)
    comments: list[dict[str, Any]] = field(default_factory=list)
    kits: list[dict[str, Any]] = field(default_factory=list)
    insecure_tls: bool = False
    source: str = "vitrocad"


class SourceAdapter(ABC):
    """Выборка замечаний, листов и комплектов из внешнего источника."""

    source: str = ""

    @property
    def insecure_tls(self) -> bool:
        """True, если проверка TLS отключена (предупреждение в sync_log)."""
        return False

    @abstractmethod
    async def fetch_snapshot(self) -> SourceSnapshot:
        """Получить полный срез данных источника."""

    async def fetch_changes(self) -> SourceSnapshot:
        """Инкрементальная выборка (по умолчанию — полный срез)."""
        return await self.fetch_snapshot()
