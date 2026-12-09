"""Доменная сущность ImplementationPlan и ImplementationPlanItem.

Реализационный след решения: план-периоды, человеко-часы, DoD-критерии
и ссылки на элементы состава работ (`BacklogItem`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import ImplementationPlanStatus


@dataclass
class ImplementationPlanItem:
    """Элемент реализационного следа (одна строка плана).

    Args:
        implementation_plan_id: UUID плана (N:1).
        backlog_item_id: UUID элемента состава работ.
        plan_start_date: Начало план-периода.
        plan_end_date: Конец план-периода.
        man_hours: Человеко-часы.
        dod_criteria: DoD-критерии (непустой список для передачи).

    Kwargs:
        priority: Переопределение приоритета (1–5), если задано.
        order_index: Порядок в плане.
        id: UUID строки.
        created_at/updated_at: Метки.
    """

    implementation_plan_id: UUID
    backlog_item_id: UUID
    plan_start_date: date
    plan_end_date: date
    man_hours: Decimal
    dod_criteria: list[str] = field(default_factory=list)
    priority: int | None = None
    order_index: int = 0
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class ImplementationPlan:
    """План реализации решения (версия следа, шаг 5.2).

    Args:
        management_decision_id: UUID решения (N:1).
        payload_version: Версия схемы передачи следа (К1/К2).

    Kwargs:
        version: Номер версии плана (растёт при пересмотре).
        status: Статус передачи (draft/ready/sent/failed).
        sent_at: Когда передан.
        last_error: Последняя ошибка передачи (без токенов).
        items: Строки плана (для сборки payload).
        id: UUID плана.
        created_at/updated_at: Метки.
    """

    management_decision_id: UUID
    payload_version: str

    version: int = 1
    status: ImplementationPlanStatus = ImplementationPlanStatus.DRAFT
    sent_at: datetime | None = None
    last_error: str | None = None
    items: list[ImplementationPlanItem] = field(default_factory=list)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
