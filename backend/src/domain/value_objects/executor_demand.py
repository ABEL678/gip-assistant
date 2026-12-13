"""Расчёт количества исполнителей по объёму работ и договорному сроку.

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

Здесь только **величины и отказы** расчёта; сама арифметика — в
`domain/services/executor_demand_service.py` (домен без I/O), склейка с К4/К2
и хранение решения — в `section_executor_plan_service.py`.

Ключевое правило: нехватка данных — это состояние `not_available` с причиной,
а не ноль. `required_executors = 0` означает «работы не осталось», и путать это
с «посчитать не из чего» запрещено.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

#: Норма рабочего дня по умолчанию (чел.-ч). Параметр расчёта, не константа
#: отрасли: договор может задать другую норму, поэтому он приходит аргументом.
WORK_HOURS_PER_DAY = Decimal("8.00")


class ExecutorDemandState(StrEnum):
    """Состояние расчёта: посчитан или не из чего считать."""

    AVAILABLE = "available"
    NOT_AVAILABLE = "not_available"


#: Коды причин `not_available` (машинно-читаемые; текст — `reason_text`).
REASON_NO_CONTRACT_DATES = "no_contract_dates"
REASON_NO_VOLUME = "no_volume"
REASON_DEADLINE_EXPIRED = "deadline_expired"

#: Причина → объяснение для человека (UI и API отдают одно и то же).
REASON_TEXT: dict[str, str] = {
    REASON_NO_CONTRACT_DATES: (
        "нет договорных сроков этапа: в релиз-этапе не заполнены "
        "плановые даты начала и окончания"
    ),
    REASON_NO_VOLUME: (
        "нет объёма работ раздела: в снимке К4 нет строки burn-up этого "
        "раздела (или скорость ещё не принималась)"
    ),
    REASON_DEADLINE_EXPIRED: (
        "договорный срок истёк: доступных рабочих дней нет, делить не на что"
    ),
}


class ExecutorPlanError(Exception):
    """Базовая ошибка планирования исполнителей (домен)."""


class VolumeNotAvailableError(ExecutorPlanError):
    """Объём раздела неизвестен — решение руководителя нельзя проверить.

    Отдельный тип, а не `ValueError`: API отвечает на него конфликтом данных
    (409), а не ошибкой валидации тела (422) — тело корректно, нет факта.
    """

    def __init__(self, section_code: str | None = None) -> None:
        self.section_code = section_code
        prefix = f"раздел {section_code}: " if section_code else ""
        super().__init__(
            prefix
            + "объём работ неизвестен (нет снимка К4 по разделу) — "
            "распределение сил проверить нечем"
        )


class SplitExceedsVolumeError(ExecutorPlanError):
    """Свои силы и субподряд вместе больше объёма работ раздела."""

    def __init__(
        self,
        *,
        volume_hours: Decimal,
        own_hours: Decimal,
        subcontract_hours: Decimal,
        section_code: str | None = None,
    ) -> None:
        self.volume_hours = volume_hours
        self.own_hours = own_hours
        self.subcontract_hours = subcontract_hours
        self.section_code = section_code
        total = own_hours + subcontract_hours
        prefix = f"раздел {section_code}: " if section_code else ""
        super().__init__(
            prefix
            + f"сумма своих сил ({own_hours}) и субподряда "
            f"({subcontract_hours}) = {total} ч больше объёма работ "
            f"({volume_hours} ч)"
        )


class ExecutorPlanDeniedError(ExecutorPlanError):
    """Актор не вправе менять решение по этому разделу."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


@dataclass(frozen=True)
class ExecutorDemand:
    """Результат расчёта «сколько исполнителей нужно на остаток объёма».

    Поля заполняются и при `not_available` — насколько они известны: причина
    отказа не должна скрывать те данные, которые всё же есть (объём или
    срок), иначе UI нечем объяснить расчёт.

    Args:
        state: `available` — расчёт есть; `not_available` — считать не из чего.
        reason: Код причины (`REASON_*`), `None` при `available`.
        reason_text: Объяснение причины для человека.
        norm_hours_total: Полный объём работ раздела, чел.-ч (К4 `total`).
        norm_hours_accepted: Принятые нормо-часы раздела, чел.-ч (К4).
        norm_hours_remaining: Остаток к выполнению, чел.-ч (не отрицательный).
        working_days: Рабочих дней в сроке (Пн–Пт, включительно).
        hours_per_day: Норма рабочего дня, принятая в расчёте.
        available_hours: `working_days × hours_per_day` — часы одного исполнителя.
        required_executors: `ceil(remaining / available_hours)`; `None` при
            `not_available`, `0` — работ не осталось.
        planned_start_date / planned_end_date: Договорные даты этапа (К2).
        counted_from: Дата, с которой считается срок (`max(начало, сегодня)`).
    """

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

    @property
    def is_available(self) -> bool:
        """Расчёт состоялся (есть количество исполнителей, в том числе 0)."""
        return self.state is ExecutorDemandState.AVAILABLE

    def executors_for_hours(self, hours: Decimal | None) -> int | None:
        """Сколько исполнителей нужно на часть объёма (свои силы / субподряд).

        Та же арифметика, что и у общего расчёта (ceil по доступным часам):
        руководитель раздела должен видеть свои числа в одной шкале с
        требованием ГИПа. `None`, если расчёт недоступен или часов нет.
        """
        if not self.is_available or self.available_hours in (None, 0):
            return None
        if hours is None:
            return None
        return _ceil_positive(hours, self.available_hours)


def _ceil_positive(value: Decimal, divisor: Decimal) -> int:
    """`ceil(value / divisor)` без отрицательных нулей (делитель > 0)."""
    if value <= 0:
        return 0
    return int((value / divisor).to_integral_value(rounding="ROUND_CEILING"))
