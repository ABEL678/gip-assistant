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

#: Допустимый диапазон нормы рабочего дня, чел.-ч. Снизу — рабочий день не
#: может быть короче часа, сверху — сутки (норму задаёт ГИП проекта/договор,
#: а не руководитель раздела): без верхней границы норма превращается в
#: управляемый делитель формулы и подделывает снимок `required_executors`.
MIN_HOURS_PER_DAY = Decimal("1")
MAX_HOURS_PER_DAY = Decimal("24")

#: Предел количества исполнителей в расчёте: `section_executor_plans.
#: required_executors` — `SmallInteger` (до 32 767), а снимок обязан быть
#: правдоподобным; выход за предел — отказ (422), а не `DataError` при `flush`.
MAX_REQUIRED_EXECUTORS = 999


class ExecutorDemandState(StrEnum):
    """Состояние расчёта: посчитан или не из чего считать."""

    AVAILABLE = "available"
    NOT_AVAILABLE = "not_available"


#: Коды причин `not_available` (машинно-читаемые; текст — `reason_text`).
REASON_NO_CONTRACT_DATES = "no_contract_dates"
REASON_NO_VOLUME = "no_volume"
REASON_DEADLINE_EXPIRED = "deadline_expired"
REASON_RESULT_OUT_OF_RANGE = "result_out_of_range"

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
        "договорный срок истёк: доступных рабочих дней не осталось, поэтому "
        "число людей на остаток срока посчитать не из чего"
    ),
    REASON_RESULT_OUT_OF_RANGE: (
        "расчёт даёт неправдоподобно много исполнителей (больше "
        f"{MAX_REQUIRED_EXECUTORS}): проверьте объём раздела в снимке К4 и "
        "договорный срок этапа"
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


class NegativeHoursError(ExecutorPlanError):
    """Часы решения отрицательные — это неверное решение, а не превышение.

    Отдельный тип, потому что сообщение `SplitExceedsVolumeError` («сумма
    больше объёма») для `own_hours = -5` ложно: причина отказа обязана
    совпадать с фактом.
    """

    def __init__(
        self,
        *,
        own_hours: Decimal,
        subcontract_hours: Decimal,
        section_code: str | None = None,
    ) -> None:
        self.own_hours = own_hours
        self.subcontract_hours = subcontract_hours
        self.section_code = section_code
        prefix = f"раздел {section_code}: " if section_code else ""
        super().__init__(
            prefix
            + "часы не могут быть отрицательными: "
            f"свои силы {own_hours} ч, субподряд {subcontract_hours} ч"
        )


class HoursPerDayOutOfRangeError(ExecutorPlanError):
    """Норма рабочего дня вне допустимого диапазона (1..24 ч).

    Отдельный тип: в API это отказ валидации (422), а не конфликт данных,
    и не внутренняя ошибка — норма пришла из тела запроса.
    """

    def __init__(self, hours_per_day: Decimal) -> None:
        self.hours_per_day = hours_per_day
        super().__init__(
            f"норма рабочего дня {hours_per_day} ч вне допустимого диапазона "
            f"{MIN_HOURS_PER_DAY}..{MAX_HOURS_PER_DAY} ч"
        )


class RequiredExecutorsOutOfRangeError(ExecutorPlanError):
    """Расчёт даёт больше исполнителей, чем допустимо (`MAX_REQUIRED_EXECUTORS`).

    Защищает снимок `required_executors` (`SmallInteger`) от переполнения на
    `flush`: вместо необработанного 500 — отказ с числами и подсказкой, что
    проверить (объём К4, договорный срок).
    """

    def __init__(
        self,
        *,
        required_executors: int,
        section_code: str | None = None,
    ) -> None:
        self.required_executors = required_executors
        self.section_code = section_code
        prefix = f"раздел {section_code}: " if section_code else ""
        super().__init__(
            prefix
            + f"расчёт даёт {required_executors} исполнителей — это больше "
            f"допустимого предела {MAX_REQUIRED_EXECUTORS}; проверьте объём "
            "раздела в снимке К4 и договорный срок этапа"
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
            `not_available`, `0` — работ не осталось. При `deadline_expired`
            число **остаётся** (оценка по исходному договорному окну) — это
            справка «сколько людей нужно было бы», а не расчёт по остатку
            срока; отсутствие числа означает, что и в исходном окне рабочих
            дней не было.
        planned_start_date / planned_end_date: Договорные даты этапа (К2).
        counted_from: Дата, с которой считается срок (`max(начало, сегодня)`).
        contract_working_days: Рабочих дней в исходном договорном окне этапа
            (`[planned_start_date, planned_end_date]`) — база оценки при
            `deadline_expired`.
        overdue_working_days: На сколько рабочих дней договорный срок уже
            просрочен (0 — не просрочен).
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
    contract_working_days: int | None = None
    overdue_working_days: int | None = None

    @property
    def is_overdue(self) -> bool:
        """Договорный срок просрочен (число людей — оценка, а не расчёт)."""
        return bool(self.overdue_working_days)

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
