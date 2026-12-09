"""Доменная сущность BacklogItemRfiLink (SLA-зависимость RFI, шаг 5.3).

Связь «элемент состава работ ↔ RFI-задача» (`Task(is_rfi=true)`) с типом SLA.
Влияние на прогноз (`affects_forecast`, `impact_days`) — факт для расчёта
вехи 7 (BI); в 5.3 только хранение и подсветка просрочки.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

SLA_TYPES: tuple[str, ...] = ("response", "delivery", "escalation")


@dataclass
class BacklogItemRfiLink:
    """Привязка RFI к элементу состава работ.

    Args:
        backlog_item_id: UUID элемента состава работ.
        rfi_task_id: UUID RFI-задачи (`Task.is_rfi == True`).

    Kwargs:
        sla_type: Тип SLA (`response`/`delivery`/`escalation`).
        affects_forecast: Влияет ли на прогноз (расчёт — веха 7).
        impact_days: Оценка сдвига в днях (0…365).
        id: UUID связи.
    """

    # Обязательные (без default)
    backlog_item_id: UUID
    rfi_task_id: UUID

    # Опциональные (с default)
    sla_type: str = "response"
    affects_forecast: bool = True
    impact_days: int | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
