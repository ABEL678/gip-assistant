"""Доменные value-объекты контура спайна (шаг 5.2).

Чистый stdlib: dataclass'ы, канонизация payload и производные ключи.
Никаких fastapi/sqlalchemy/pydantic (AGENTS.md).

Правила (МАСТЕР-СПЕКА 8.0 §0.3):

- внутренние UUID не попадают в payload/`external_ids`;
- ключ идемпотентности строки реестра — `external_id + payload_version`
  (§0.3 п. 3); хранимая форма хешируется, чтобы уложиться в `String(200)`;
- ключ вызова (outbox/`Idempotency-Key`) — `call:` + sha256 канонического тела;
- `payload_version` = схема + хеш содержимого: изменение тела даёт новый ключ.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    SpineCallStatus,
)


def _json_default(value: Any) -> Any:
    """Сериализация Decimal/date/UUID-независимых типов для канонизации."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):  # защита: внутренние UUID в payload не идут
        raise ValueError("внутренний UUID не сериализуется в payload обмена")
    raise TypeError(f"несerialизуемый тип payload: {type(value)!r}")


def canonical_json(payload: dict[str, Any]) -> str:
    """Каноническая JSON-строка: sort_keys, без пробелов, UTF-8 как есть."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def payload_digest(payload: dict[str, Any]) -> str:
    """sha256 канонического тела payload (hex)."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def message_payload_version(schema: str, payload: dict[str, Any]) -> str:
    """Версия payload сообщения: `<schema>.<hash12>` (схема + контент)."""
    return f"{schema}.{payload_digest(payload)[:12]}"


#: Поля конверта pull-ответа К3–К5, которые меняются при каждом вызове и
#: фактом не являются: момент формирования снимка (`generated_at`) и его
#: собственная версия (`payload_version` — самоописание, в свой хеш не входит).
VOLATILE_PAYLOAD_KEYS = frozenset({"generated_at", "payload_version"})


def fact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Факт конверта: тело без волатильных полей (§7.1 — версия на факт)."""
    return {
        key: value
        for key, value in payload.items()
        if key not in VOLATILE_PAYLOAD_KEYS
    }


def fact_payload_version(schema: str, payload: dict[str, Any]) -> str:
    """Версия **факта**: `<schema>.<hash12>` канонического JSON без волатильных.

    Отличие от `message_payload_version` — только в отбрасывании
    `VOLATILE_PAYLOAD_KEYS`. Нужна приёмной стороне pull: два ответа СОД по
    неизменным фактам отличаются лишь `generated_at`, и версия пакета вместо
    версии факта превращала бы каждый повтор в новый ключ идемпотентности
    (§7.1, дефект D2 живого прогона К3).
    """
    return message_payload_version(schema, fact_payload(payload))


def link_idempotency_key(
    source: ExternalIdSource,
    external_id: str,
    payload_version: str,
) -> str:
    """Хранимая форма ключа строки реестра (укладывается в String(200)).

    Семантика §0.3 п. 3 (`external_id + payload_version`) сохраняется;
    хеширование — деталь реализации.
    """
    raw = f"{source.value}|{external_id}|{payload_version}".encode()
    return "lnk:" + hashlib.sha256(raw).hexdigest()[:40]


def call_key_for(
    project_code: str,
    stage_external_id: str,
    schema: str,
    body: dict[str, Any],
) -> str:
    """Ключ вызова: `call:` + sha256(контекст + каноническое тело)."""
    raw = "|".join(
        [project_code, stage_external_id, schema, canonical_json(body)]
    ).encode("utf-8")
    return "call:" + hashlib.sha256(raw).hexdigest()[:40]


@dataclass
class GoalCandidate:
    """Кандидат цели цикла (черновик-предложение, human-in-the-loop).

    `approved_by`/`approved_at` — доказательство утверждения ГИПом;
    в payload уходят только `formulation` и `approved_at` (UUID не выходит).
    """

    formulation: str
    approved_by: UUID | None = None
    approved_at: datetime | None = None


@dataclass
class ExternalStructure:
    """Принятая из СОД базовая структура (К1 вверх)."""

    external_id: str
    object_type: ExternalIdObjectType | None
    payload_version: str
    payload_hash: str | None = None
    formulation: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExternalStructureMapping:
    """Сопоставление внешней структуры с внутренним объектом."""

    external_id: str
    object_type: ExternalIdObjectType
    object_id: UUID


#: Чем чинится причина отказа приёмника (аудит К1, B1; §7.3 ред. 2.7).
#: Человек должен видеть не только код причины, но и действие: «повторить»
#: без указания, что именно исправить, оставляет тот же вечный отказ.
REJECTED_REASON_FIXES: dict[str, str] = {
    "unknown_section_code": (
        "кода раздела нет в составе К0-a — обновите состав разделов "
        "и повторите отправку"
    ),
    "payload_rejected": (
        "элемент не прошёл проверку полей §7.1 — исправьте элемент "
        "и повторите отправку"
    ),
    "version_rollback": (
        "версия старее активной в СОД — измените элемент (новая версия) "
        "и повторите отправку"
    ),
    "object_mismatch": (
        "external_id занят другим объектом в СОД — сверьте реестр "
        "и повторите отправку"
    ),
    "idempotency_conflict": (
        "та же версия с другим содержимым — измените элемент "
        "и повторите отправку"
    ),
}

#: Подсказка для незнакомой причины: догадку не выдаём за диагноз.
REJECTED_REASON_DEFAULT_FIX = (
    "разберите причину в ответе СОД и повторите отправку"
)


@dataclass
class RejectedElement:
    """Элемент пакета, отклонённый приёмником СОД (`rejected[]`, §7.3).

    Аудит К1 (B1): отклонённый элемент **не считается доставленным** — его
    `payload_hash` не фиксируется, поэтому следующая отправка повторит его.
    `reason` — код причины от СОД (`unknown_section_code`, `payload_rejected`,
    `version_rollback`, …), `detail` — исходный `detail` приёмника.
    """

    external_id: str
    reason: str
    detail: dict[str, Any] = field(default_factory=dict)
    index: int | None = None

    def as_diagnostic(self) -> str:
        """Строка для человека: что отклонено, почему и чем чинится."""
        hint = REJECTED_REASON_FIXES.get(
            self.reason, REJECTED_REASON_DEFAULT_FIX
        )
        where = "" if self.index is None else f" (позиция {self.index})"
        return (
            f"СОД отклонил элемент {self.external_id}{where}: "
            f"{self.reason} — {hint}"
        )


def parse_rejected_elements(
    body: dict[str, Any] | None,
) -> list[RejectedElement]:
    """`rejected[]` ответа К1 → список отклонённых элементов.

    Форма записи приёмника — `{index, external_id, reason, detail}` (§7.3
    ред. 2.7, п. 2 «форма `rejected[]`»). Неразборчивые записи (нет
    `external_id`) пропускаются: по ним нельзя понять, какой элемент СОД
    не принял, а «непонятное» нельзя выдать за «доставлено».
    """
    if not isinstance(body, dict):
        return []
    raw = body.get("rejected")
    if not isinstance(raw, list):
        return []
    rejected: list[RejectedElement] = []
    for record in raw:
        if not isinstance(record, dict):
            continue
        external_id = str(record.get("external_id") or "").strip()
        if not external_id:
            continue
        index = record.get("index")
        detail = record.get("detail")
        rejected.append(
            RejectedElement(
                external_id=external_id,
                reason=str(record.get("reason") or "unknown"),
                detail=dict(detail) if isinstance(detail, dict) else {},
                index=index if isinstance(index, int) else None,
            )
        )
    return rejected


@dataclass
class K1PushResult:
    """Результат передачи состава работ (К1 вниз).

    `rejected` — элементы, которые СОД отклонил в ответе `200 partial`
    (§7.3). Они **не доставлены**: хеш не зафиксирован, повтор обязателен
    (аудит К1, B1). `items_sent` — сколько элементов ушло в HTTP;
    принято = `items_sent - len(rejected)`.
    """

    status: SpineCallStatus
    external_ids: list[str] = field(default_factory=list)
    call_key: str | None = None
    outbox_id: UUID | None = None
    spine_call_log_ids: list[UUID] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    items_sent: int = 0
    skipped: bool = False
    rejected: list[RejectedElement] = field(default_factory=list)


@dataclass
class K2PushResult:
    """Результат передачи рамки этапа (К2).

    `outcome`/`message`/`unknown_section_codes` — разбор отказа СОД по области
    этапа (пакет Г9, §5.2.1): `409 state_conflict` с неизвестными кодами
    приходит в ГИП человеческим текстом «обновите состав (К0-a) и повторите»,
    а не как сбой сети. Пустые поля означают прежнее поведение: отказ ушёл
    исключением в общий маппинг ошибок спайна.
    """

    status: SpineCallStatus
    external_ids: list[str] = field(default_factory=list)
    call_key: str | None = None
    outbox_id: UUID | None = None
    spine_call_log_ids: list[UUID] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    skipped: bool = False
    outcome: str | None = None
    message: str | None = None
    unknown_section_codes: list[str] = field(default_factory=list)


@dataclass
class K1PullResult:
    """Результат pull базовых структур СОД (К1 вверх)."""

    structures: list[ExternalStructure] = field(default_factory=list)
    unmatched: list[ExternalStructure] = field(default_factory=list)
    skipped: bool = False
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class K1IngestResult:
    """Результат идемпотентной регистрации базовых структур."""

    registered: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SpineArtifactRef:
    """Ссылка на артефакт в payload: метаданные + ключ, без байтов."""

    s3_key: str
    checksum: str
    size: int
    content_type: str
    payload_version: str
