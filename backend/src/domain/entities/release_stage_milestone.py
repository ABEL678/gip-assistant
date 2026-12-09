"""Доменная сущность ReleaseStageMilestone (Веха приёмки/экспертизы)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import MilestoneType


@dataclass
class ReleaseStageMilestone:
    """Веха релиз-этапа: приёмка или экспертиза (шаг 5.1).

    Args:
        release_stage_id: UUID релиз-этапа (N:1).
        formulation: Формулировка вехи.
        milestone_type: Тип вехи (приёмка/экспертиза).

    Kwargs:
        planned_date: Плановая дата.
        actual_date: Фактическая дата (NULL — веха не наступила).
        spine_external_id: Стабильный идентификатор обмена с СОД (К2),
            генерируется один раз при первом push; не производный от UUID.
        id: UUID вехи.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    # Обязательные (без default)
    release_stage_id: UUID
    formulation: str
    milestone_type: MilestoneType

    # Опциональные (с default)
    planned_date: date | None = None
    actual_date: date | None = None
    spine_external_id: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
