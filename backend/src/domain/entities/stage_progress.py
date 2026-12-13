"""Доменная сущность StageProgress (снимок факта К3/К4, шаг 5.3).

Семантика: **неизменяемый снимок факта** конкретного контракта
(append-only, без редактирования). История = несколько строк разных
`payload_version`; последний снимок — по `received_at`.

- К3: одна строка на комплект (`external_id` = id комплекта в СОД);
  плюс одна строка на **этап** — снимок отчёта о покрытии разделов
  (`external_id` = `spine_external_id` этапа, §5.8);
- К4: одна строка на срез этапа (`external_id` = `spine_external_id` этапа).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    IncrementStatus,
    SpineContract,
)


@dataclass
class StageProgress:
    """Снимок факта К3/К4 по релиз-этапу.

    Args:
        release_stage_id: UUID релиз-этапа (N:1).
        contract: Контракт K3/K4.
        external_id: id комплекта (К3) или id этапа в СОД (К4).
        payload_version: `<schema>.<hash12>` — ключ идемпотентности.

    Kwargs:
        increment_status: Статус комплекта (только К3).
        status_changed_at: Когда статус сменился (только К3).
        norm_hours_accepted: Принятые нормо-часы (К4).
        norm_hours_total: Знаменатель burn-up (К4).
        burnup: Разделы ПП № 87 с принятыми/полными нормо-часами (К4).
        increments: Детализация по комплектам (К4).
        backlog_item_external_ids: Элементы состава, покрытые комплектом (К3).
        forecast_acceptance_date: Прогноз приёмки — факт СОД (К4).
        forecast_generated_at: Когда прогноз рассчитан в СОД (К4).
        plan_deviation_norm_hours: Отклонение от плана, нормо-часы (К4).
        plan_deviation_days: Отклонение от плана, дни (К4).
        coverage_applied: `true` — область этапа ограничена, покрытие считалось
            (`false` — не ограничена, `None` — снимок покрытия не передан).
        section_scope: Эхо применённой области этапа (`null` — все разделы).
        section_coverage: Строки §5.8.1 как есть (`None` при
            `coverage_applied=false`).
        uncovered_sections: Коды разделов области с `has_gap=true`.
        out_of_scope_waves: Циклы этапа вне объявленной области (§5.3.1).
        source: Источник истины (по умолчанию СОД).
        payload_hash: sha256 канонического тела ответа.
        raw: Принятый факт как есть.
        received_at: Когда снимок принят.
        id: UUID снимка.
    """

    # Обязательные (без default)
    release_stage_id: UUID
    contract: SpineContract
    external_id: str
    payload_version: str

    # Опциональные (с default)
    increment_status: IncrementStatus | None = None
    status_changed_at: datetime | None = None
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    burnup: list[dict[str, Any]] = field(default_factory=list)
    increments: list[dict[str, Any]] = field(default_factory=list)
    backlog_item_external_ids: list[str] = field(default_factory=list)
    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None
    # Отчёт о покрытии разделов К3 (§5.8, ред. 2.1): одна строка на **этап**
    # (`external_id` = `spine_external_id` этапа, как у снимка К4), не на
    # комплект. `coverage_applied=None` — снимок покрытия этим ответом не
    # передан; у строк комплектов К3 поля покрытия всегда `None`.
    coverage_applied: bool | None = None
    section_scope: list[str] | None = None
    section_coverage: list[dict[str, Any]] | None = None
    uncovered_sections: list[str] = field(default_factory=list)
    out_of_scope_waves: int | None = None
    # Полнота снимка К4 (дефект «молча пустая панель», аудит 2026-12-15):
    # `data_state` — `complete`/`partial`/`empty`/`not_implemented`,
    # `completeness` — что СОД сказал о своих данных (причина, `not_implemented`,
    # `approximation`, `basis`, отсутствующие группы). `None` — ответ К4
    # признаков неполноты не содержал (у строк К3 всегда `None`).
    data_state: str | None = None
    completeness: dict[str, Any] | None = None
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_hash: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    received_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    # ---------- Проекции конверта ред. 2.7 (К4/К5, §4.1/§4.2) ----------
    #
    # `summary`/`cycles`/`not_implemented[]` сохраняются в `raw` (принятый факт
    # как есть) — отдельной колонки не заводим: снимок append-only, а форма
    # блока объявлена контрактом и может расширяться (§4.6). Проекции нужны,
    # чтобы панель читала числа 2.7 после перезагрузки, а не пустоту.

    @property
    def summary(self) -> dict[str, Any] | None:
        """`summary` конверта (К4 — сводка скорости, К5 — счётчики)."""
        block = self.raw.get("summary") if isinstance(self.raw, dict) else None
        return dict(block) if isinstance(block, dict) else None

    @property
    def cycles(self) -> list[dict[str, Any]]:
        """`cycles[]` конверта К4 ред. 2.7 (пусто — строк не было)."""
        rows = self.raw.get("cycles") if isinstance(self.raw, dict) else None
        if not isinstance(rows, list):
            return []
        return [dict(row) for row in rows if isinstance(row, dict)]

    @property
    def not_implemented_fields(self) -> list[str]:
        """Имена величин из `not_implemented[]`: что СОД не отдаёт."""
        rows = (
            self.raw.get("not_implemented")
            if isinstance(self.raw, dict)
            else None
        )
        if not isinstance(rows, list):
            return []
        fields: list[str] = []
        for row in rows:
            if isinstance(row, dict):
                name = str(row.get("field") or "").strip()
            else:
                name = str(row or "").strip()
            if name:
                fields.append(name)
        return fields
