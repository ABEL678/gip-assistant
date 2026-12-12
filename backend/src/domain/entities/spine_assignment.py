"""Доменная сущность «задание сверху» — замороженный факт задания.

**Зачем отдельная запись.** `external_id` задания выводится из существа
решения и потому стабилен, но СОД сравнивает ещё и `payload_hash`, а в факт
входит `assigned_at`. Если считать момент решения заново на каждый HTTP-вызов,
повтор после недоставленного ответа принесёт другой хеш при том же
`external_id` → `409 idempotency_conflict`, который человек прочитает как
ложное «в СОД уже задано другое значение» (аудит Г11, B1).

Отсюда правило модуля: **груз задания (тело §3.7 вместе с `assigned_at` и
версией сообщения) фиксируется один раз** при создании записи и при каждом
повторе отправляется байт-в-байт тем же. Запись же хранит исход разбора
ответа (`outcome`): повтор гасится только доказанным `applied`/`duplicate`,
а не любым `2xx` (аудит Г11, M2).

Чистый stdlib: домен не зависит от fastapi/sqlalchemy/pydantic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.spine_assignment import (
    SETTLED_OUTCOMES,
    AssignmentKind,
    AssignmentOutcome,
)


@dataclass
class AssignmentFact:
    """Замороженный факт одного задания (`external_id` — первичный ключ).

    Args:
        external_id: `gip-assign-<hex16>` (§1.2) — идентификатор обмена.
        project_code: Периметр задания.
        kind: `object_type` либо `section` (§3.7).
        value: Заданное значение.
        reason: Основание задания (обязательно).
        assigned_at: Момент решения; входит в факт и в хеш — не пересчитывается.
        payload: Тело §3.7, замороженное при создании; при повторе — как есть.
        payload_version: Версия сообщения `<schema>.<hash12>` того же тела.

    Kwargs:
        name: Наименование раздела (только `kind="section"`).
        outcome: Последний разобранный исход; `None` — ответа ещё не разбирали.
        http_status: HTTP-код последнего ответа СОД.
        id: UUID записи (внутренний, наружу не выходит).
        created_at / updated_at: Метки записи (БД).
    """

    external_id: str
    project_code: str
    kind: AssignmentKind
    value: str
    reason: str
    assigned_at: datetime
    payload: dict[str, Any] = field(default_factory=dict)
    payload_version: str = ""
    name: str | None = None
    outcome: AssignmentOutcome | None = None
    http_status: int | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def settled(self) -> bool:
        """Задание закрыто доказанным успехом — повтор можно не отправлять.

        `settled` — только `applied`/`duplicate` из ответа СОД
        (`SETTLED_OUTCOMES`). Любой иной исход, включая `2xx` без понятного
        статуса, закрытым не считается: иначе повтор молча выдавал бы
        «уже применено» без подтверждения (§3.7, аудит Г11 M2).
        """
        return self.outcome in SETTLED_OUTCOMES
