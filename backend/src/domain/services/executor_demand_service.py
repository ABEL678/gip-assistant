"""Расчёт количества исполнителей: объём работ → договорный срок → люди.

Формула (и её обоснование — `_analysis/gip_executors_planning.md`):

    V_remaining = max(0, V_total − V_accepted)        # остаток объёма, чел.-ч
    D           = рабочих дней (Пн–Пт) в [max(начало, сегодня), окончание]
    H_avail     = D × H_day                            # часы одного исполнителя
    N_req       = ceil(V_remaining / H_avail)

Почему так:

* объём — факт К4 (`burnup[].total_norm_hours`/`accepted_norm_hours`), решение
  владельца: «скорость считается на основании объема работ»;
* делитель — **договорный срок** этапа (К2), а не историческая скорость СОД:
  в К4 нет нормо-часов/день (скорость отдаётся циклами), а требуемая средняя
  скорость и есть «объём / срок»; факт СОД (`forecast_acceptance_date`)
  остаётся справкой для UI, а не делителем;
* остаток, а не полный объём: принятые нормо-часы уже не требуют людей;
* округление вверх: дробного исполнителя не бывает, а показывать оптимизм
  («хватит 2.1 человека») — значит планировать заведомую просрочку.

Домен без I/O: даты, числа и «сегодня» приходят аргументами.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from backend.src.domain.value_objects.executor_demand import (
    REASON_DEADLINE_EXPIRED,
    REASON_NO_CONTRACT_DATES,
    REASON_NO_VOLUME,
    REASON_TEXT,
    WORK_HOURS_PER_DAY,
    ExecutorDemand,
    ExecutorDemandState,
    SplitExceedsVolumeError,
    VolumeNotAvailableError,
)

_WEEKEND = frozenset({5, 6})  # Saturday, Sunday (date.weekday)


def count_working_days(start: date, end: date) -> int:
    """Рабочих дней на отрезке [start, end] включительно (Пн–Пт).

    Производственный календарь (праздники, переносы) в проекте отсутствует,
    поэтому исключаются только выходные — это ограничение модели, а не
    недосмотр: оно зафиксировано в `docs/context/API.md` и в записке шага.
    `end < start` даёт `0` («срока не осталось»), а не отрицательное число.
    """
    if end < start:
        return 0
    days = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() not in _WEEKEND:
            days += 1
        cursor += timedelta(days=1)
    return days


def calculate_executor_demand(
    *,
    norm_hours_total: Decimal | None,
    norm_hours_accepted: Decimal | None = None,
    planned_start_date: date | None,
    planned_end_date: date | None,
    today: date | None = None,
    hours_per_day: Decimal = WORK_HOURS_PER_DAY,
) -> ExecutorDemand:
    """Сколько исполнителей нужно на остаток объёма в договорный срок.

    Порядок отказов (первый сработавший объясняет состояние):

    1. нет договорных дат этапа → `no_contract_dates`;
    2. нет объёма раздела в К4 → `no_volume`;
    3. рабочих дней в сроке не осталось → `deadline_expired`.

    Проверка «нет объёма» идёт **после** сроков: срок — это то, без чего не
    существует самого расчёта, а объём может быть неизвестен и при живом сроке.

    Args:
        norm_hours_total: Полный объём работ раздела, чел.-ч (К4 `total`).
        norm_hours_accepted: Принятые нормо-часы раздела, чел.-ч (К4).
        planned_start_date: Договорное начало этапа (К2 `planned_start_date`).
        planned_end_date: Договорное окончание этапа (К2 `planned_end_date`).
        today: Дата расчёта; `None` — системная (подменяется в тестах).
        hours_per_day: Норма рабочего дня, чел.-ч (по умолчанию 8).

    Returns:
        `ExecutorDemand`: при `not_available` — причина и известные величины,
        при `available` — `required_executors` (`0` — работ не осталось).
    """
    moment = today or date.today()
    per_day = hours_per_day if hours_per_day > 0 else WORK_HOURS_PER_DAY
    total = norm_hours_total
    accepted = norm_hours_accepted or Decimal("0")
    remaining = (
        max(Decimal("0"), total - accepted) if total is not None else None
    )

    base = {
        "norm_hours_total": total,
        "norm_hours_accepted": norm_hours_accepted,
        "norm_hours_remaining": remaining,
        "hours_per_day": per_day,
        "planned_start_date": planned_start_date,
        "planned_end_date": planned_end_date,
    }

    if planned_start_date is None or planned_end_date is None:
        return _not_available(REASON_NO_CONTRACT_DATES, **base)

    counted_from = max(planned_start_date, moment)
    working_days = count_working_days(counted_from, planned_end_date)

    if total is None:
        return _not_available(
            REASON_NO_VOLUME, working_days=working_days, **base
        )
    if working_days <= 0:
        return _not_available(
            REASON_DEADLINE_EXPIRED, working_days=working_days, **base
        )

    available_hours = Decimal(working_days) * per_day
    required = 0
    if remaining and remaining > 0:
        required = int(
            (remaining / available_hours).to_integral_value(
                rounding="ROUND_CEILING"
            )
        )
    return ExecutorDemand(
        state=ExecutorDemandState.AVAILABLE,
        working_days=working_days,
        available_hours=available_hours,
        required_executors=required,
        counted_from=counted_from,
        **base,
    )


def _not_available(
    reason: str,
    *,
    working_days: int | None = None,
    **fields,
) -> ExecutorDemand:
    """Состояние «посчитать не из чего» с причиной и тем, что всё же известно."""
    return ExecutorDemand(
        state=ExecutorDemandState.NOT_AVAILABLE,
        reason=reason,
        reason_text=REASON_TEXT[reason],
        required_executors=None,
        working_days=working_days,
        **fields,
    )


def ensure_split_within_volume(
    *,
    norm_hours_total: Decimal | None,
    own_hours: Decimal,
    subcontract_hours: Decimal,
    section_code: str | None = None,
) -> None:
    """Проверить, что свои силы и субподряд вместе не больше объёма раздела.

    Валидация идёт по **полному** объёму (`V_total`), а не по остатку:
    «свои силы» и «субподряд» — части одного и того же объёма работ, который
    руководитель раздела распределяет целиком. Отрицательные часы отвергаются
    той же ошибкой: это не «минус субподряд», а неверное решение.

    Raises:
        VolumeNotAvailableError: объём неизвестен (нет К4 по разделу) —
            проверять нечем, поэтому решение не принимается.
        SplitExceedsVolumeError: сумма больше объёма или часы отрицательны.
    """
    if own_hours < 0 or subcontract_hours < 0:
        raise SplitExceedsVolumeError(
            volume_hours=norm_hours_total or Decimal("0"),
            own_hours=own_hours,
            subcontract_hours=subcontract_hours,
            section_code=section_code,
        )
    if norm_hours_total is None:
        raise VolumeNotAvailableError(section_code)
    split_total = own_hours + subcontract_hours
    if split_total > norm_hours_total:
        raise SplitExceedsVolumeError(
            volume_hours=norm_hours_total,
            own_hours=own_hours,
            subcontract_hours=subcontract_hours,
            section_code=section_code,
        )


def explain_demand(
    demand: ExecutorDemand, *, section_code: str | None = None
) -> str:
    """Объяснение расчёта для человека — однострочник с подстановкой чисел.

    Формула прозрачна только тогда, когда рядом с результатом видно, из чего он
    собран: UI показывает эту строку под карточкой, и ГИП с руководителем
    раздела спорят о данных, а не о «магии системы». При `not_available` строка
    называет причину и **не** содержит нуля-результата.
    """
    prefix = f"Раздел {section_code}: " if section_code else ""
    if not demand.is_available:
        return prefix + (demand.reason_text or "расчёт недоступен")

    total = _fmt(demand.norm_hours_total)
    accepted = _fmt(demand.norm_hours_accepted)
    remaining = _fmt(demand.norm_hours_remaining)
    available = _fmt(demand.available_hours)
    days = demand.working_days
    per_day = _fmt(demand.hours_per_day)
    result = demand.required_executors
    return (
        f"{prefix}объём {total} ч − принято {accepted} ч = {remaining} ч; "
        f"рабочих дней {days} × {per_day} ч = {available} ч на исполнителя; "
        f"{remaining} / {available} = {result} (округление вверх) "
        f"→ требуется исполнителей: {result}"
    )


def _fmt(value: Decimal | None) -> str:
    """Число для текста: без хвостовых нулей, `None` — прочерк."""
    if value is None:
        return "—"
    normalized = value.normalize()
    text = format(normalized, "f")
    return text
