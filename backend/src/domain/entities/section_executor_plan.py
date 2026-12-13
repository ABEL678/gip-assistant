"""Сущности решения по исполнителям раздела.

`SectionExecutorPlan` — что руководитель раздела решил по паре
«этап договора + раздел»: сколько часов делаем своими силами, сколько отдаём
на субподряд. `SectionExecutorPlanHistory` — запись истории этого решения
(append-only, кто/когда/что).

Домен не знает ни о К4, ни о К2: объём и требуемое количество людей приходят
в решение снимком (`norm_hours_volume`, `required_executors`) — их считает
сервис и передаёт сюда. Так история решения остаётся объяснимой даже когда
снимок К4 сменится.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

#: Действия в истории решения (см. CheckConstraint таблицы истории).
ACTION_CREATED = "created"
ACTION_UPDATED = "updated"


@dataclass
class SectionExecutorPlan:
    """Распределение объёма работ раздела между своими силами и субподрядом."""

    project_id: UUID
    release_stage_id: UUID
    project_section_id: UUID
    section_code: str
    norm_hours_volume: Decimal
    own_hours: Decimal
    subcontract_hours: Decimal
    required_executors: int | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def total_hours(self) -> Decimal:
        """Сколько часов распределено решением (свои + субподряд)."""
        return self.own_hours + self.subcontract_hours

    @property
    def unassigned_hours(self) -> Decimal:
        """Остаток объёма, который решением ещё не распределён.

        Не отрицательный: сумма частей ограничена объёмом (домен и БД), но
        при смене снимка К4 объём мог уменьшиться — тогда показываем `0`, а не
        отрицательную величину.
        """
        return max(Decimal("0"), self.norm_hours_volume - self.total_hours)


@dataclass(frozen=True)
class SectionExecutorPlanHistory:
    """Запись истории решения: было → стало, кто и когда."""

    plan_id: UUID
    action: str
    new_own_hours: Decimal
    new_subcontract_hours: Decimal
    norm_hours_volume: Decimal
    old_own_hours: Decimal | None = None
    old_subcontract_hours: Decimal | None = None
    changed_by: UUID | None = None
    changed_at: datetime | None = None
    id: UUID | None = None
