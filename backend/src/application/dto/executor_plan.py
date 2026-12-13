"""DTO планирования исполнителей по разделам (решение владельца).

Внутренние UUID допустимы — это ключи интерфейса ГИПа, а не обмен с СОД.
Ответ несёт и числа расчёта, и его объяснение (`explanation`): UI обязан
показать формулу подстановкой, а не только результат — иначе «откуда 3
исполнителя» не проверить.

`state = "not_available"` — расчёт невозможен (`reason`/`reason_text`
называют причину), `required_executors = null`. Ноль в этом поле означает
«работ не осталось», а не «нет данных».
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.src.domain.value_objects.executor_demand import (
    WORK_HOURS_PER_DAY,
    ExecutorDemandState,
)


class ExecutorDemandRead(BaseModel):
    """Расчёт количества исполнителей: формула целиком, с подстановкой."""

    state: ExecutorDemandState
    reason: str | None = None
    reason_text: str | None = None
    norm_hours_total: Decimal | None = None
    norm_hours_accepted: Decimal | None = None
    norm_hours_remaining: Decimal | None = None
    working_days: int | None = None
    hours_per_day: Decimal = WORK_HOURS_PER_DAY
    available_hours: Decimal | None = None
    required_executors: int | None = None
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    counted_from: date | None = None


class SectionExecutorDecisionRead(BaseModel):
    """Принятое решение руководителя раздела."""

    id: UUID
    own_hours: Decimal
    subcontract_hours: Decimal
    norm_hours_volume: Decimal
    unassigned_hours: Decimal
    required_executors: int | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None


class SectionExecutorPlanRead(BaseModel):
    """Карточка раздела: спрос ГИПа, решение руководителя и объяснение."""

    release_stage_id: UUID
    project_section_id: UUID
    section_code: str
    section_name: str
    section_order: int
    demand: ExecutorDemandRead
    decision: SectionExecutorDecisionRead | None = None
    own_executors: int | None = None
    subcontract_executors: int | None = None
    forecast_acceptance_date: date | None = None
    can_edit: bool = True
    explanation: str


class SectionExecutorPlanUpdate(BaseModel):
    """Решение руководителя раздела по разделу этапа.

    Часы проверяются доменом против объёма раздела (`sum <= volume`), поэтому
    здесь только неотрицательность: объём — данные К4, а не вход запроса.
    """

    release_stage_id: UUID
    project_section_id: UUID
    own_hours: Decimal = Field(ge=0, description="Часы своими силами")
    subcontract_hours: Decimal = Field(ge=0, description="Часы на субподряд")
    hours_per_day: Decimal | None = Field(
        default=None,
        gt=0,
        description="Норма рабочего дня для пересчёта часов в людей",
    )


class SectionExecutorPlanHistoryRead(BaseModel):
    """Строка истории решений: было → стало, кто и когда."""

    id: UUID
    action: str
    old_own_hours: Decimal | None = None
    old_subcontract_hours: Decimal | None = None
    new_own_hours: Decimal
    new_subcontract_hours: Decimal
    norm_hours_volume: Decimal
    changed_by: UUID | None = None
    changed_at: datetime | None = None
