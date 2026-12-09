"""Доменная сущность SpineOutboxEntry (очередь недоставленного, шаг 5.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    SpineContract,
    SpineDirection,
    SpineOutboxStatus,
)


@dataclass
class SpineOutboxEntry:
    """Недоставленный вызов спайна (таблица spine_outbox).

    Args:
        contract: Контракт K1…K5.
        method: HTTP-метод.
        path: Подготовленный путь (без base_url).
        payload: Тело вызова (без байтов и внутренних UUID).
        payload_version: Версия payload сообщения.
        call_key: Ключ вызова (уникален, дедупликация).

    Kwargs:
        direction: Направление (по умолчанию TO_SOD).
        mode: Режим формирования (`all`/`trace`) — область supersede.
        external_ids: Идентификаторы обмена.
        management_decision_id: Связанное решение (для догонки статуса).
        implementation_plan_id: Связанный план (для догонки статуса).
        registry_updates: Per-item обновления реестра после доставки K1.
        status: Статус строки (по умолчанию PENDING).
        attempts: Сделано попыток разбора.
        max_attempts: Лимит попыток.
        next_attempt_at: Время следующей попытки (NULL — можно сразу).
        last_error: Последняя ошибка (без токенов).
        last_http_status: Код ответа СОД.
        sent_at: Когда доставлено.
        id: UUID строки.
        created_at/updated_at: Метки.
    """

    contract: SpineContract
    method: str
    path: str
    payload: dict[str, Any]
    payload_version: str
    call_key: str

    direction: SpineDirection = SpineDirection.TO_SOD
    mode: str = "all"
    external_ids: list[str] = field(default_factory=list)
    management_decision_id: UUID | None = None
    implementation_plan_id: UUID | None = None
    registry_updates: list[dict[str, Any]] = field(default_factory=list)
    status: SpineOutboxStatus = SpineOutboxStatus.PENDING
    attempts: int = 0
    max_attempts: int = 5
    next_attempt_at: datetime | None = None
    last_error: str | None = None
    last_http_status: int | None = None
    sent_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
