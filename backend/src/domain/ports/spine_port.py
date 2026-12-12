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
    """Базовая ошибка контура спайна.

    `code` и `details` — конверт ошибок §2.2 (`{"status": "error", "code":
    ..., "error": ..., "details": {...}}`), разобранный адаптером. Они нужны,
    чтобы домен различал ответы **одного HTTP-кода** с разным смыслом: оба
    `409` Г11 (`state_conflict` с `details.reason="value_already_set"` —
    «в СОД уже другое значение» и `idempotency_conflict` — «эта версия уже
    приходила с другим хешем») человеку говорят разное, а `422` без
    `details.reason` — не «нет основания» (аудит Г11, M1/S2).
    """

    def __init__(
        self,
        message: str = "",
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code: str | None = code
        self.details: dict[str, Any] = dict(details or {})

    @property
    def reason(self) -> str | None:
        """`details.reason` конверта §2.2 (например `value_already_set`)."""
        value = self.details.get("reason")
        return str(value) if isinstance(value, str) else None

    @property
    def current_value(self) -> str | None:
        """`details.current_value`: какое значение уже задано в СОД."""
        value = self.details.get("current_value")
        return str(value) if value not in (None, "") else None


class SpineUnavailableError(SpineError):
    """СОД недоступен: транспорт, таймаут или лимит попыток."""


class SpineAuthError(SpineError):
    """401: нет/невалидный/истёкший токен."""


class SpineScopeError(SpineError):
    """403 или отсутствие ожидаемого scope у токена."""


class SpinePayloadRejectedError(SpineError):
    """400/422: payload отклонён валидацией СОД."""


class SpinePayloadConflictError(SpineError):
    """409: доменный конфликт, а не отказ формы — смыслов несколько.

    Три различимых смысла одного кода (разбираются по `code`/`details.reason`,
    а не по тексту ошибки):

    - конфликт идемпотентности (тот же ключ, другое тело, §5.5);
    - «кода нет в актуальном составе К0-a» — `state_conflict` с
      `details.unknown_section_codes` (§5.2.1): лечится обновлением состава и
      повтором того же груза;
    - «внешний идентификатор уже связан с другой записью» — `state_conflict` с
      `details.reason="external_id_object_mismatch"` (§7.1): состав тут ни при
      чём, нужен разбор реестра.

    Человеческие тексты на каждый смысл — в
    `value_objects/release_stage_scope.py` (`classify_section_scope_refusal`),
    тот же приём, что у Г11.
    """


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
    #: Query-параметры запроса (`?ключ=значение`). Отдельное поле, а не
    #: склейка в `path`: путь остаётся нормативным из контракта (§4), а
    #: транспорт кодирует параметры сам (пробелы, кириллица, `+`).
    query: dict[str, str] | None = None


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
