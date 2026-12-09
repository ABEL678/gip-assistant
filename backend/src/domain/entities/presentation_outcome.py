"""Доменная сущность PresentationOutcome (протокол предъявления К5, 5.3).

Замечания хранятся **append-only** и не редактируются: `remarks`/`raw` —
копия входа. Из замечаний создаются `Task` (blocking/major) и core
`Decision(decision_type=presentation)` (rejected) — связь фиксируется в
`remark_actions` без правки исходных фактов.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    PresentationOutcomeStatus,
)


@dataclass
class PresentationOutcome:
    """Протокол предъявления комплекта (факт СОД).

    Args:
        release_stage_id: UUID релиз-этапа (N:1).
        external_id: id протокола предъявления в СОД.
        outcome: Исход протокола.
        payload_version: `<schema>.<hash12>` — ключ идемпотентности.

    Kwargs:
        increment_external_id: Предъявленный комплект.
        presented_at: Дата предъявления.
        remarks: Замечания как есть (без правок).
        backlog_item_external_ids: Элементы состава, к которым отнесены
            замечания (из payload или выведены из К3 по комплекту).
        remark_actions: Созданные Task/Decision: `{kind, source_key,
            remark_external_id, object_id, created_at}`; внутренние UUID —
            только в БД, в обмен и текст UI не выходят.
        source: Источник истины (по умолчанию СОД).
        payload_hash: sha256 канонического тела ответа.
        raw: Тело протокола целиком.
        received_at: Когда протокол принят.
        id: UUID записи.
    """

    # Обязательные (без default)
    release_stage_id: UUID
    external_id: str
    outcome: PresentationOutcomeStatus
    payload_version: str

    # Опциональные (с default)
    increment_external_id: str | None = None
    presented_at: datetime | None = None
    remarks: list[dict[str, Any]] = field(default_factory=list)
    backlog_item_external_ids: list[str] = field(default_factory=list)
    remark_actions: list[dict[str, Any]] = field(default_factory=list)
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_hash: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    received_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
