"""Доменная сущность SpineCallLog (Каркас журнала вызовов спайна).

Правило обмена (шаг 5.1, §4 плана, К1–К5):

- `external_ids` — набор идентификаторов обмена (`ExternalIdLink.external_id`),
  внутренние UUID в журнал не пишутся;
- `error` — текст ошибки без токенов и секретов.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)


@dataclass
class SpineCallLog:
    """Запись журнала вызова спайна (шаг 5.1).

    Args:
        contract: Контракт K1…K5.
        direction: Направление вызова.
        status: Статус вызова.

    Kwargs:
        external_ids: Идентификаторы обмена, участвовавшие в вызове.
        duration_ms: Длительность вызова, мс.
        error: Текст ошибки (без токенов).
        payload_version: Версия схемы payload.
        http_status: Код ответа СОД.
        request_id: Идентификатор корреляции с логами.
        id: UUID записи журнала.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    # Обязательные (без default)
    contract: SpineContract
    direction: SpineDirection
    status: SpineCallStatus

    # Опциональные (с default)
    external_ids: list[str] = field(default_factory=list)
    duration_ms: int | None = None
    error: str | None = None
    #: Ответ СОД как есть — только для отказов применения, которые человек
    #: обязан разобрать глазами (например, расхождение `uncovered_sections`
    #: с `has_gap`, §5.8.1 п. 4). В остальных исходах `None`: тело не хранится
    #: ради экономии журнала.
    response_body: dict | None = None
    payload_version: str | None = None
    http_status: int | None = None
    request_id: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
