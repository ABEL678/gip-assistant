"""Доменная сущность ExternalIdLink (Реестр соответствия с СОД).

Правило обмена (шаг 5.1, §4 плана, К1–К5):

- единственный идентификатор обмена — `external_id` (строка СОД);
- `object_id` — **внутренний UUID**, не сериализуется как идентификатор
  обмена: не выходит в DTO обмена и в payload контрактов;
- `SpineCallLog.external_ids` содержит только `external_id`, без UUID.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
)


class ExternalIdLinkConflictError(Exception):
    """Конфликт реестра external_id (доменное правило, не ошибка БД).

    Активная пара `(source, external_id)` уже связана с другим объектом или
    другой версией payload. Новую ссылку нельзя молча подменить: требуется
    явная деактивация старой (supersede).
    """


@dataclass
class ExternalIdLink:
    """Связь внутреннего объекта с идентификатором СОД (шаг 5.1).

    Полиморфная схема: `object_type` + `object_id` (внутренний UUID без FK),
    `source` + `external_id` — идентификатор обмена, `idempotency_key` —
    `external_id + payload_version` (§0.3 п. 3 МАСТЕР-СПЕКИ 8.0). Хранимая
    форма ключа может быть хешированной (`lnk:` + sha256) — это деталь
    реализации, семантика «external_id + версия payload» сохраняется.
    `payload_hash` (sha256 канонического тела) входит в полное сравнение
    идемпотентного повтора: тот же ключ при другом теле — конфликт.

    Активная пара `(source, external_id)` уникальна (частичный UNIQUE
    `WHERE is_active`); superseded-ссылки остаются историей с `is_active=False`.

    Args:
        object_type: Тип внутреннего объекта.
        object_id: Внутренний UUID объекта (без FK, целостность — сервисом).
        source: Источник идентификатора.
        external_id: Идентификатор обмена (никогда не внутренний UUID).
        payload_version: Версия схемы payload (К1/K2/…).
        idempotency_key: Ключ идемпотентности обмена.

    Kwargs:
        is_active: Признак активной ссылки (по умолчанию True).
        payload_hash: sha256 тела payload («тот же ответ без побочных эффектов»).
        id: UUID записи реестра.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    # Обязательные (без default)
    object_type: ExternalIdObjectType
    object_id: UUID
    source: ExternalIdSource
    external_id: str
    payload_version: str
    idempotency_key: str

    # Опциональные (с default)
    is_active: bool = True
    payload_hash: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
