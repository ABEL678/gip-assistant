"""Тесты расчёта количества исполнителей (формула и её границы).

Формула: `ceil(остаток объёма / (рабочие дни × норма дня))`. Здесь проверяются
и арифметика, и то, что нехватка данных даёт `not_available` с причиной, а не
ноль (`0` означает «работ не осталось» — это другое утверждение).
"""

from datetime import date
from decimal import Decimal

import pytest

from backend.src.domain.services.executor_demand_service import (
    calculate_executor_demand,
    count_working_days,
    ensure_split_within_volume,
)
from backend.src.domain.value_objects.executor_demand import (
    REASON_DEADLINE_EXPIRED,
    REASON_NO_CONTRACT_DATES,
    REASON_NO_VOLUME,
    ExecutorDemandState,
    NegativeHoursError,
    SplitExceedsVolumeError,
    VolumeNotAvailableError,
)

#: Понедельник — удобная точка отсчёта: 5 рабочих дней = пн–пт.
MONDAY = date(2027, 3, 1)
FRIDAY = date(2027, 3, 5)
NEXT_MONDAY = date(2027, 3, 8)


def test_count_working_days_skips_weekend() -> None:
    """Пн–вс — 5 рабочих дней: выходные не оплачиваются людьми."""
    assert count_working_days(MONDAY, date(2027, 3, 7)) == 5


def test_count_working_days_single_working_day() -> None:
    """Один рабочий день — граница «срок ровно в день»."""
    assert count_working_days(MONDAY, MONDAY) == 1


def test_count_working_days_weekend_only_is_zero() -> None:
    """Отрезок только из выходных — рабочих дней нет (делить не на что)."""
    assert count_working_days(date(2027, 3, 6), date(2027, 3, 7)) == 0


def test_count_working_days_reversed_range_is_zero() -> None:
    """Окончание раньше начала — ноль, а не отрицательное число."""
    assert count_working_days(FRIDAY, MONDAY) == 0


def test_demand_exact_division() -> None:
    """800 чел.-ч за 10 рабочих дней по 8 ч — ровно 10 исполнителей."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("800"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=MONDAY,
        planned_end_date=date(2027, 3, 12),  # пн–пт, 10 рабочих дней
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.AVAILABLE
    assert demand.working_days == 10
    assert demand.available_hours == Decimal("80.00")
    assert demand.required_executors == 10


def test_demand_rounds_up() -> None:
    """801 чел.-ч при тех же 80 доступных часах — 11, а не 10.01."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("801"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=MONDAY,
        planned_end_date=date(2027, 3, 12),
        today=MONDAY,
    )
    assert demand.required_executors == 11


def test_demand_subtracts_accepted_hours() -> None:
    """Принятые нормо-часы вычитаются: 100 − 40 = 60 → ceil(60/40) = 2."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("100"),
        norm_hours_accepted=Decimal("40"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,  # 5 рабочих дней × 8 ч = 40 ч
        today=MONDAY,
    )
    assert demand.norm_hours_remaining == Decimal("60")
    assert demand.required_executors == 2


def test_demand_zero_remaining_is_zero_not_unavailable() -> None:
    """Объём закрыт приёмкой: 0 исполнителей и состояние `available`."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("100"),
        norm_hours_accepted=Decimal("100"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.AVAILABLE
    assert demand.required_executors == 0


def test_demand_accepted_above_total_does_not_go_negative() -> None:
    """Принято больше объёма (дефект данных СОД) — остаток 0, не отрицательный."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("100"),
        norm_hours_accepted=Decimal("150"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.norm_hours_remaining == Decimal("0")
    assert demand.required_executors == 0


def test_demand_starts_counting_from_today_when_start_in_past() -> None:
    """Начало в прошлом — срок считается с сегодня, а не с прошедшей даты."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("80"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=date(2027, 1, 4),
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.counted_from == MONDAY
    assert demand.working_days == 5
    assert demand.required_executors == 2


def test_demand_respects_hours_per_day() -> None:
    """Норма дня — параметр: 4 ч/день удваивает требуемое количество людей."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("80"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
        hours_per_day=Decimal("4"),
    )
    assert demand.available_hours == Decimal("20.00")
    assert demand.required_executors == 4


def test_demand_requires_contract_dates() -> None:
    """Без договорных дат этапа — `not_available` с причиной, а не ноль."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("100"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=None,
        planned_end_date=None,
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.NOT_AVAILABLE
    assert demand.reason == REASON_NO_CONTRACT_DATES
    assert demand.required_executors is None
    assert demand.reason_text


def test_demand_requires_volume() -> None:
    """Нет объёма раздела в К4 — `not_available/no_volume`, срок сохраняется."""
    demand = calculate_executor_demand(
        norm_hours_total=None,
        norm_hours_accepted=None,
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.NOT_AVAILABLE
    assert demand.reason == REASON_NO_VOLUME
    assert demand.required_executors is None
    # Срок известен и показан: причина не должна стирать известные данные.
    assert demand.working_days == 5
    assert demand.planned_end_date == FRIDAY


def test_demand_expired_deadline_keeps_estimate_not_none() -> None:
    """Договорный срок истёк — причина названа, но число людей остаётся.

    Правка по аудиту (I-3): раньше `required_executors` исчезал (`None`), и
    просроченный этап выпадал из планирования целиком. Теперь число — оценка
    по исходному договорному окну с пометкой о просрочке.
    """
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("100"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=date(2027, 1, 4),
        planned_end_date=date(2027, 1, 8),
        today=MONDAY,
    )
    assert demand.state is ExecutorDemandState.NOT_AVAILABLE
    assert demand.reason == REASON_DEADLINE_EXPIRED
    assert demand.required_executors == 3  # 100 ч / (5 дн. × 8 ч) → 2.5 → 3
    assert demand.overdue_working_days is not None
    assert demand.working_days == 0


def test_executors_for_hours_uses_same_scale() -> None:
    """Часы руководителя переводятся в людей той же арифметикой (ceil)."""
    demand = calculate_executor_demand(
        norm_hours_total=Decimal("80"),
        norm_hours_accepted=Decimal("0"),
        planned_start_date=MONDAY,
        planned_end_date=FRIDAY,
        today=MONDAY,
    )
    assert demand.executors_for_hours(Decimal("40")) == 1
    assert demand.executors_for_hours(Decimal("41")) == 2
    assert demand.executors_for_hours(Decimal("0")) == 0


def test_executors_for_hours_none_when_unavailable() -> None:
    """При недоступном расчёте перевод часов в людей не выдумывается."""
    demand = calculate_executor_demand(
        norm_hours_total=None,
        norm_hours_accepted=None,
        planned_start_date=None,
        planned_end_date=None,
        today=MONDAY,
    )
    assert demand.executors_for_hours(Decimal("40")) is None


def test_split_equal_to_volume_is_allowed() -> None:
    """Сумма ровно равна объёму — допустимая граница."""
    ensure_split_within_volume(
        norm_hours_total=Decimal("100"),
        own_hours=Decimal("60"),
        subcontract_hours=Decimal("40"),
        section_code="КЖ",
    )


def test_split_above_volume_is_rejected() -> None:
    """Сумма больше объёма — отказ с фактическими числами в сообщении."""
    with pytest.raises(SplitExceedsVolumeError) as err:
        ensure_split_within_volume(
            norm_hours_total=Decimal("100"),
            own_hours=Decimal("70"),
            subcontract_hours=Decimal("40"),
            section_code="КЖ",
        )
    assert "КЖ" in str(err.value)
    assert err.value.volume_hours == Decimal("100")


def test_split_negative_hours_are_rejected() -> None:
    """Отрицательные часы — неверное решение, а не «минус субподряд»."""
    with pytest.raises(NegativeHoursError):
        ensure_split_within_volume(
            norm_hours_total=Decimal("100"),
            own_hours=Decimal("120"),
            subcontract_hours=Decimal("-20"),
        )


def test_split_without_volume_is_rejected() -> None:
    """Объём неизвестен — проверять нечем, решение не принимается."""
    with pytest.raises(VolumeNotAvailableError):
        ensure_split_within_volume(
            norm_hours_total=None,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("5"),
            section_code="ОВ",
        )
