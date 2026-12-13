"""Границы расчёта исполнителей: правка по аудиту планирования исполнителей.

Проверяется то, что аудит нашёл дефектным и что до правки падало:

* норма рабочего дня вне 1..24 ч — отказ домена, а не «2 000 000 человек»
  и не 500 на `smallint` (B-1);
* расчёт больше `MAX_REQUIRED_EXECUTORS` — отказ с числами (B-1);
* `explanation` больше не печатает ложное равенство `остаток / часы = N`
  и ложное `объём − принято = 0` (I-1);
* отрицательные часы — причина «часы не могут быть отрицательными» (I-4);
* при истёкшем сроке число людей остаётся как оценка по исходному
  договорному окну с пометкой о просрочке (I-3).
"""

from datetime import date
from decimal import Decimal

import pytest

from backend.src.domain.services.executor_demand_service import (
    calculate_executor_demand,
    count_working_days,
    ensure_split_within_volume,
    explain_demand,
)
from backend.src.domain.value_objects.executor_demand import (
    MAX_HOURS_PER_DAY,
    MAX_REQUIRED_EXECUTORS,
    MIN_HOURS_PER_DAY,
    REASON_DEADLINE_EXPIRED,
    REASON_RESULT_OUT_OF_RANGE,
    ExecutorDemandState,
    HoursPerDayOutOfRangeError,
    NegativeHoursError,
    RequiredExecutorsOutOfRangeError,
)

MONDAY = date(2027, 3, 1)
FRIDAY = date(2027, 3, 5)


# ---------------------------------------------------------------------------
# B-1: норма рабочего дня — границы и роль источника
# ---------------------------------------------------------------------------


def test_hours_per_day_below_minimum_is_rejected() -> None:
    """Норма 0.0001 ч (проба аудита) отвергается доменом, а не даёт 2 000 000."""
    with pytest.raises(HoursPerDayOutOfRangeError) as err:
        calculate_executor_demand(
            norm_hours_total=Decimal("800"),
            norm_hours_accepted=Decimal("0"),
            planned_start_date=MONDAY,
            planned_end_date=FRIDAY,
            today=MONDAY,
            hours_per_day=Decimal("0.0001"),
        )
    assert err.value.hours_per_day == Decimal("0.0001")
    assert "1" in str(err.value) and "24" in str(err.value)


def test_hours_per_day_zero_and_negative_are_rejected() -> None:
    """Ноль и минус — не «на нормализацию к 8», а явный отказ."""
    for value in (Decimal("0"), Decimal("-8")):
        with pytest.raises(HoursPerDayOutOfRangeError):
            calculate_executor_demand(
                norm_hours_total=Decimal("100"),
                norm_hours_accepted=Decimal("0"),
                planned_start_date=MONDAY,
                planned_end_date=FRIDAY,
                today=MONDAY,
                hours_per_day=value,
            )


def test_hours_per_day_boundaries_are_inclusive() -> None:
    """Границы 1 и 24 ч допустимы (это диапазон, а не «открытый интервал»)."""
    for value in (MIN_HOURS_PER_DAY, MAX_HOURS_PER_DAY):
        demand = calculate_executor_demand(
            norm_hours_total=Decimal("80"),
            norm_hours_accepted=Decimal("0"),
            planned_start_date=MONDAY,
            planned_end_date=FRIDAY,
            today=MONDAY,
            hours_per_day=value,
        )
        assert demand.state is ExecutorDemandState.AVAILABLE
        assert demand.hours_per_day == value


def test_hours_per_day_above_maximum_is_rejected() -> None:
    """1000 ч в сутки — тоже подделка делителя, отвергается сверху."""
    with pytest.raises(HoursPerDayOutOfRangeError):
        calculate_executor_demand(
            norm_hours_total=Decimal("800"),
            norm_hours_accepted=Decimal("0"),
            planned_start_date=MONDAY,
            planned_end_date=FRIDAY,
            today=MONDAY,
            hours_per_day=Decimal("1000"),
        )


def test_required_executors_above_limit_is_rejected() -> None:
    """Огромный объём К4 не доходит до `smallint`: 422-семантика, не 500."""
    with pytest.raises(RequiredExecutorsOutOfRangeError) as err:
        calculate_executor_demand(
            norm_hours_total=Decimal("10000000"),
            norm_hours_accepted=Decimal("0"),
            planned_start_date=MONDAY,
            planned_end_date=MONDAY,  # 1 рабочий день × 8 ч = 8 ч на человека
            today=MONDAY,
        )
    assert err.value.required_executors > MAX_REQUIRED_EXECUTORS


# ---------------------------------------------------------------------------
# I-1: объяснение не врёт про деление
# ---------------------------------------------------------------------------


def test_explanation_prints_exact_quotient_and_rounding_separately() -> None:
    """810 ч / 40 ч = 20.25, а не «= 21»: частное и округление — раздельно."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("810"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.required_executors == 21
    text = explain_demand(demand, section_code="АР")
    assert "20.25" in text
    assert "= 21" in text  # результат округления назван отдельным шагом
    assert "810 ч / 40 ч = 20.25" in text
    assert "810 / 40 = 21" not in text


def test_explanation_is_truthful_when_accepted_above_total() -> None:
    """Принято больше объёма — отдельная формулировка, без «= 0» из разности."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("810"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    text = explain_demand(demand, section_code="АР")
    assert "принято больше объёма" in text
    assert "800 ч − принято 810 ч = 0 ч" not in text
    assert demand.required_executors == 0


def test_explanation_of_zero_remaining_says_work_is_done() -> None:
    """Остатка нет — строка говорит «работ не осталось», а не делит ноль."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("800"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    text = explain_demand(demand)
    assert "работ не осталось" in text
    assert "требуется исполнителей: 0" in text


# ---------------------------------------------------------------------------
# I-4: причина отказа на отрицательные часы
# ---------------------------------------------------------------------------


def test_negative_hours_reason_matches_the_fact() -> None:
    """`own_hours = -5` — «часы не могут быть отрицательными», не «больше объёма»."""
    with pytest.raises(NegativeHoursError) as err:
        ensure_split_within_volume(
            norm_hours_total=Decimal("100"),
            own_hours=Decimal("-5"),
            subcontract_hours=Decimal("0"),
            section_code="КЖ",
        )
    message = str(err.value)
    assert "отрицательными" in message
    assert "больше объёма" not in message
    assert "-5" in message
    assert err.value.own_hours == Decimal("-5")


def test_negative_hours_are_rejected_even_when_volume_unknown() -> None:
    """Причина «отрицательные часы» не подменяется на «объём неизвестен»."""
    with pytest.raises(NegativeHoursError):
        ensure_split_within_volume(
            norm_hours_total=None,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("-1"),
        )


# ---------------------------------------------------------------------------
# I-3: истёкший срок — число людей остаётся с пометкой
# ---------------------------------------------------------------------------


def test_expired_deadline_keeps_executors_with_overdue_mark() -> None:
    """Срок истёк — число людей не исчезает: остаётся оценка + просрочка."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=date(2027, 1, 4),
        planned_end_date=date(2027, 1, 8),  # 5 рабочих дней в прошлом
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.NOT_AVAILABLE
    assert demand.reason == REASON_DEADLINE_EXPIRED
    # Число не исчезло: оценка по исходному договорному окну 5 × 8 = 40 ч.
    assert demand.required_executors == 20
    assert demand.contract_working_days == 5
    # Просрочка считается рабочими днями после договорного окончания.
    assert demand.overdue_working_days == count_working_days(
        date(2027, 1, 9), MONDAY
    )
    assert demand.is_overdue
    assert "просрочено" in (demand.reason_text or "")


def test_expired_deadline_explanation_names_estimate_source() -> None:
    """Объяснение прямо говорит, что число — оценка по исходному окну."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=date(2027, 1, 4),
        planned_end_date=date(2027, 1, 8),
        today=MONDAY,
    )
    text = explain_demand(demand, section_code="АР")
    assert "Оценка по исходному договорному окну" in text
    assert "800 ч / 40 ч = 20" in text
    assert "срок истёк" in text


def test_expired_deadline_without_any_working_day_has_no_number() -> None:
    """Если и в исходном окне рабочих дней не было — числа действительно нет."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=date(2027, 1, 9),  # суббота
        planned_end_date=date(2027, 1, 10),  # воскресенье
        today=MONDAY,
    )
    assert demand.reason == REASON_DEADLINE_EXPIRED
    assert demand.required_executors is None
    assert demand.contract_working_days == 0


def test_result_out_of_range_reason_is_described() -> None:
    """Код причины «расчёт вне диапазона» присутствует в контракте."""
    assert REASON_RESULT_OUT_OF_RANGE == "result_out_of_range"
