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
    MAX_HOURS_PER_DAY,
    MAX_REQUIRED_EXECUTORS,
    MIN_HOURS_PER_DAY,
    REASON_DEADLINE_EXPIRED,
    REASON_NO_CONTRACT_DATES,
    REASON_NO_VOLUME,
    REASON_TEXT,
    WORK_HOURS_PER_DAY,
    ExecutorDemand,
    ExecutorDemandState,
    HoursPerDayOutOfRangeError,
    NegativeHoursError,
    RequiredExecutorsOutOfRangeError,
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
        hours_per_day: Норма рабочего дня, чел.-ч (по умолчанию 8), в
            диапазоне `MIN_HOURS_PER_DAY..MAX_HOURS_PER_DAY`.

    Returns:
        `ExecutorDemand`: при `not_available` — причина и известные величины,
        при `available` — `required_executors` (`0` — работ не осталось).
        При `deadline_expired` число людей тоже возвращается — как **оценка**
        по исходному договорному окну (`contract_working_days`) с явной
        пометкой о просрочке (`overdue_working_days`), а не как расчёт по
        остатку срока.

    Raises:
        HoursPerDayOutOfRangeError: норма рабочего дня вне диапазона 1..24 ч.
        RequiredExecutorsOutOfRangeError: расчёт даёт больше
            `MAX_REQUIRED_EXECUTORS` исполнителей (проверка перед записью
            снимка в `SmallInteger`).
    """
    if not (MIN_HOURS_PER_DAY <= hours_per_day <= MAX_HOURS_PER_DAY):
        raise HoursPerDayOutOfRangeError(hours_per_day)
    moment = today or date.today()
    per_day = hours_per_day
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
        return not_available(REASON_NO_CONTRACT_DATES, **base)

    counted_from = max(planned_start_date, moment)
    working_days = count_working_days(counted_from, planned_end_date)
    contract_days = count_working_days(planned_start_date, planned_end_date)

    if total is None:
        return not_available(
            REASON_NO_VOLUME,
            working_days=working_days,
            contract_working_days=contract_days,
            **base,
        )
    if working_days <= 0:
        return _deadline_expired(
            contract_days=contract_days,
            overdue_days=count_working_days(
                planned_end_date + timedelta(days=1), moment
            ),
            remaining=remaining,
            per_day=per_day,
            **base,
        )

    available_hours = Decimal(working_days) * per_day
    required = 0
    if remaining and remaining > 0:
        required = int(
            (remaining / available_hours).to_integral_value(
                rounding="ROUND_CEILING"
            )
        )
        if required > MAX_REQUIRED_EXECUTORS:
            raise RequiredExecutorsOutOfRangeError(
                required_executors=required
            )
    return ExecutorDemand(
        state=ExecutorDemandState.AVAILABLE,
        working_days=working_days,
        available_hours=available_hours,
        required_executors=required,
        counted_from=counted_from,
        contract_working_days=contract_days,
        **base,
    )


def _deadline_expired(
    *,
    contract_days: int,
    overdue_days: int,
    remaining: Decimal | None,
    per_day: Decimal,
    **base,
) -> ExecutorDemand:
    """Срок истёк: причина называется, но число людей не исчезает.

    Делить остаток на «ноль доступных дней» нельзя, поэтому число — оценка по
    **исходному** договорному окну (`contract_working_days`), и это прямо
    сказано в `reason_text`: ГИПу нужен ответ «сколько людей нужно было бы»,
    а не пустое место вместо числа. Если и в исходном окне рабочих дней не
    было, числа не будет — тогда его не из чего получить.
    """
    estimate: int | None = None
    if remaining and remaining > 0 and contract_days > 0:
        reference_hours = Decimal(contract_days) * per_day
        estimate = int(
            (remaining / reference_hours).to_integral_value(
                rounding="ROUND_CEILING"
            )
        )
        if estimate > MAX_REQUIRED_EXECUTORS:
            raise RequiredExecutorsOutOfRangeError(
                required_executors=estimate
            )

    text = REASON_TEXT[REASON_DEADLINE_EXPIRED]
    end_date = base.get("planned_end_date")
    if overdue_days > 0:
        text += f" (просрочено рабочих дней: {overdue_days})"
    if estimate is None:
        text += (
            "; оценку дать нельзя: в исходном договорном окне рабочих дней "
            f"не было (окончание {end_date:%d.%m.%Y})"
        )
    else:
        text += (
            f"; ниже — оценка по исходному договорному окну "
            f"({contract_days} раб. дн.), а не расчёт по остатку срока"
        )
    return not_available(
        REASON_DEADLINE_EXPIRED,
        working_days=0,
        contract_working_days=contract_days,
        overdue_working_days=overdue_days,
        required_executors=estimate,
        reason_text=text,
        **base,
    )


def not_available(
    reason: str,
    *,
    working_days: int | None = None,
    contract_working_days: int | None = None,
    overdue_working_days: int | None = None,
    required_executors: int | None = None,
    reason_text: str | None = None,
    **fields,
) -> ExecutorDemand:
    """Состояние «посчитать не из чего» с причиной и тем, что всё же известно."""
    return ExecutorDemand(
        state=ExecutorDemandState.NOT_AVAILABLE,
        reason=reason,
        reason_text=reason_text or REASON_TEXT[reason],
        required_executors=required_executors,
        working_days=working_days,
        contract_working_days=contract_working_days,
        overdue_working_days=overdue_working_days,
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
        NegativeHoursError: часы отрицательные (причина — «неверное
            значение», а не «сумма больше объёма»).
        SplitExceedsVolumeError: сумма больше объёма.
    """
    if own_hours < 0 or subcontract_hours < 0:
        raise NegativeHoursError(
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

    Арифметика в строке обязана быть верной: частное печатается как есть
    (с двумя знаками), округление вверх — отдельным шагом. Раньше строка
    писала `remaining / available = результат`, что верно только при делении
    без остатка и вводило в заблуждение ровно тогда, когда её читают.
    """
    prefix = f"Раздел {section_code}: " if section_code else ""
    total = _fmt(demand.norm_hours_total)
    accepted = _fmt(demand.norm_hours_accepted)
    remaining = _fmt(demand.norm_hours_remaining)
    per_day = _fmt(demand.hours_per_day)

    if not demand.is_available:
        text = prefix + (demand.reason_text or "расчёт недоступен")
        estimate = _estimate_line(demand)
        return f"{text} {estimate}" if estimate else text

    head = _remaining_head(demand, total=total, accepted=accepted,
                           remaining=remaining)
    days = demand.working_days
    available = _fmt(demand.available_hours)
    result = demand.required_executors
    if not demand.norm_hours_remaining:
        return (
            f"{prefix}{head}; рабочих дней {days} × {per_day} ч = "
            f"{available} ч на исполнителя; работ не осталось "
            f"→ требуется исполнителей: {result}"
        )
    line = _quotient_line(
        remaining=demand.norm_hours_remaining,
        available=demand.available_hours,
        result=result,
    )
    return (
        f"{prefix}{head}; рабочих дней {days} × {per_day} ч = {available} ч "
        f"на исполнителя; {line}"
    )


def _remaining_head(
    demand: ExecutorDemand,
    *,
    total: str,
    accepted: str,
    remaining: str,
) -> str:
    """Остаток объёма — без ложного «= 0» при принятом сверх объёма."""
    if (
        demand.norm_hours_total is not None
        and demand.norm_hours_accepted is not None
        and demand.norm_hours_accepted > demand.norm_hours_total
    ):
        return (
            f"объём {total} ч, принято {accepted} ч — принято больше объёма, "
            f"остаток принят за {remaining} ч"
        )
    return f"объём {total} ч − принято {accepted} ч = {remaining} ч остатка"


def _quotient_line(
    *,
    remaining: Decimal | None,
    available: Decimal | None,
    result: int | None,
) -> str:
    """`remaining / available = частное → округление вверх = N` (точные числа)."""
    if remaining is None or available in (None, 0):
        return f"требуется исполнителей: {result}"
    quotient = (remaining / available).quantize(_HUNDREDTH)
    return (
        f"{_fmt(remaining)} ч / {_fmt(available)} ч = {_fmt(quotient)} "
        f"→ округление вверх = {result} → требуется исполнителей: {result}"
    )


def _estimate_line(demand: ExecutorDemand) -> str:
    """Строка оценки при истёкшем сроке (число людей, а не пустое место)."""
    if demand.required_executors is None:
        return ""
    reference = _fmt(
        Decimal(demand.contract_working_days or 0) * demand.hours_per_day
    )
    quotient_line = _quotient_line(
        remaining=demand.norm_hours_remaining,
        available=Decimal(demand.contract_working_days or 0)
        * demand.hours_per_day,
        result=demand.required_executors,
    )
    return (
        f"Оценка по исходному договорному окну "
        f"({demand.contract_working_days} раб. дн., {reference} ч): "
        f"{quotient_line}"
    )


_HUNDREDTH = Decimal("0.01")


def _fmt(value: Decimal | None) -> str:
    """Число для текста: без хвостовых нулей, `None` — прочерк."""
    if value is None:
        return "—"
    normalized = value.normalize()
    text = format(normalized, "f")
    return text
