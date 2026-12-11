"""Порт спайна: единственный выход в СОД (шаг 5.2).

Транспорт без БД и без журнала: журналирование в `SpineCallService`
(доменный сервис), чтобы адаптер не открывал собственные транзакции.
Данные — dataclass'ы stdlib, домен не зависит от httpx.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from backend.src.domain.value_objects.enums import SpineCallStatus, SpineContract


class SpineError(RuntimeError):
    """Базовая ошибка контура спайна."""


class SpineUnavailableError(SpineError):
    """СОД недоступен: транспорт, таймаут или лимит попыток."""


class SpineAuthError(SpineError):
    """401: нет/невалидный/истёкший токен."""


class SpineScopeError(SpineError):
    """403 или отсутствие ожидаемого scope у токена."""


class SpinePayloadRejectedError(SpineError):
    """400/422: payload отклонён валидацией СОД."""


class SpinePayloadConflictError(SpineError):
    """409: конфликт идемпотентности (тот же ключ, другое тело)."""


class SpineNotFoundError(SpineError):
    """404: источника нет в СОД (проект/раздел/этап, чужая компания).

    Отдельный класс, а не общий `SpineUnavailableError`: по контракту (§2.3)
    «не найдено» — честный ответ СОД, а не сбой транспорта. Смешивая их,
    приёмник не может отличить «СОД не отвечает» от «этого там нет» и
    подставляет причину «недоступен» вместо реальной.
    """


@dataclass
class SpineRequest:
    """Один логический вызов спайна (может дать несколько попыток)."""

    contract: SpineContract
    path: str
    payload: dict[str, Any]
    payload_version: str
    call_key: str
    external_ids: list[str]
    request_id: str
    method: str = "POST"


@dataclass
class SpineAttempt:
    """Результат одной HTTP-попытки."""

    status: SpineCallStatus
    http_status: int | None
    duration_ms: int
    error: str | None = None
    skipped_reason: str | None = None


@dataclass
class SpineResponse:
    """Итог вызова: финальный статус, тело и все попытки."""

    final_status: SpineCallStatus
    http_status: int | None
    body: dict[str, Any] | None
    error: str | None
    attempts: list[SpineAttempt] = field(default_factory=list)


class SpinePort(ABC):
    """Транспортный контракт спайна."""

    @abstractmethod
    async def send(self, request: SpineRequest) -> SpineResponse:
        """Выполнить вызов СОД (с ретраями внутри) и вернуть итог.

        Не поднимает исключений: классификация — в `final_status`/`error`,
        решение о доменной ошибке принимает `SpineCallService`.
        """
