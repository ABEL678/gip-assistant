"""Порт репозитория данных CDE-tracker (change cde-tracker).

Домен не знает о PostgreSQL: сервисы работают через этот порт, адаптер —
`SqlAlchemyCdeRepository`. Данные — «сырые» словари с полями, совместимыми
с ядром `vitro_core` (id, complex, sheet_number, status, status_date, revision
для documents; id, doc_id, comment, status, author, created, fix_date,
category, category_date, category_user, category_version, … для comments).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.src.domain.cde.entities import (
    CdeCommentRow,
    CdeKitRow,
    CdeSheetRow,
)


class CdeRepository(ABC):
    """Доступ к данным CDE-tracker (листы, замечания, комплекты)."""

    @abstractmethod
    async def load_sheets(self) -> list[CdeSheetRow]:
        """Все строки листов/файлов (аналог `documents` vitro-tracker)."""

    @abstractmethod
    async def load_comments(self) -> list[CdeCommentRow]:
        """Все замечания."""

    @abstractmethod
    async def load_kits(self) -> list[CdeKitRow]:
        """Комплекты (справочник)."""

    @abstractmethod
    async def save_sheets(self, rows: list[CdeSheetRow]) -> tuple[int, int]:
        """Создать/обновить листы. Возвращает (создано, обновлено)."""

    @abstractmethod
    async def save_comments(self, rows: list[CdeCommentRow]) -> tuple[int, int]:
        """Создать/обновить замечания. Возвращает (создано, обновлено)."""

    @abstractmethod
    async def save_kits(self, rows: list[CdeKitRow]) -> tuple[int, int]:
        """Создать/обновить комплекты. Возвращает (создано, обновлено)."""

    @abstractmethod
    async def get_counts(self) -> dict[str, int]:
        """Счётчики строк по таблицам CDE-tracker."""

    @abstractmethod
    async def update_category(
        self, comment_id: int, category: str, user: str, expected_version: int
    ) -> bool:
        """Сменить категорию с optimistic locking.

        True — сохранено (версия инкрементирована); False — конфликт
        версий (кто-то сохранил раньше) — вызывающий вернёт 409.
        """

    @abstractmethod
    async def log_sync(self, entry: dict[str, Any]) -> None:
        """Добавить запись в журнал синхронизаций (`cde_sync_log`)."""

    @abstractmethod
    async def list_sync_log(self, limit: int = 50) -> list[dict[str, Any]]:
        """Последние записи журнала синхронизаций."""
