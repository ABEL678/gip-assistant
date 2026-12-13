"""Разбор и валидация ответов СОД для pull К3/К4/К5 и зеркала К0.

Чистые функции без БД: тело ответа → доменные факты. Любое нарушение
контракта поднимает `PullValidationError` — вызывающий превращает его в
`rejected` без частичной записи (план 5.3 §2.2 п. 7).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.src.domain.services.presentation_statuses import (
    parse_presentation_statuses,
)
from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    ObjectType,
    ObjectTypeSource,
    PresentationOutcomeStatus,
    SectionOrigin,
    SectionState,
    UnknownStageError,
    normalize_incoming_stage,
)
from backend.src.domain.value_objects.spine_mirror import (
    K0PresetSection,
    K0PresetSnapshot,
    K0Section,
    K0SectionsSnapshot,
)
from backend.src.domain.value_objects.spine_pull import (
    K4_STATE_COMPLETE,
    K4_STATE_EMPTY,
    K4_STATE_NOT_IMPLEMENTED,
    K4_STATE_PARTIAL,
    K5_STATE_COMPLETE,
    K5_STATE_EMPTY,
    K5_STATE_NOT_IMPLEMENTED,
    K5_STATE_PARTIAL,
    KNOWN_K3_SECTION_STATES,
    K3Coverage,
    K3IncrementFact,
    K3SectionCoverage,
    K4BurnupSection,
    K4Completeness,
    K4CycleRow,
    K4IncrementNorm,
    K4SpeedSummary,
    K5Presentation,
    K5PresentationIncrement,
    K5Remark,
    SpineNotImplementedItem,
)

MAX_ID_LEN = 200


class PullValidationError(ValueError):
    """Ответ СОД не соответствует контракту (весь ответ отклоняется)."""


@dataclass
class K4Snapshot:
    """Разобранный снимок К4 (скорость и прогноз)."""

    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    burnup: list[K4BurnupSection] = field(default_factory=list)
    increments: list[K4IncrementNorm] = field(default_factory=list)
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None
    #: `summary` конверта ред. 2.7 (§4.1): сводка этапа. `None` — конверт
    #: старой формы, где числа лежали на верхнем уровне.
    summary: K4SpeedSummary | None = None
    #: `cycles[]` конверта ред. 2.7 (§4.1) — строки циклов, порядок СОД.
    cycles: list[K4CycleRow] = field(default_factory=list)
    #: `not_implemented[]` как есть: что СОД объявил неотдаваемым (§4.1).
    not_implemented: list[SpineNotImplementedItem] = field(default_factory=list)
    #: Полнота конверта: пустой/частичный снимок не выдаётся за полный факт.
    completeness: K4Completeness | None = None

    @property
    def is_revision_27(self) -> bool:
        """Конверт новой формы: сводка и/или строки циклов (§4.1)."""
        return is_revision_27_form(self.summary, len(self.cycles))


def is_revision_27_form(summary: Any, rows_count: int) -> bool:
    """Признак конверта ред. 2.7 — **один** для К4 и К5 (§4.1/§4.2).

    Новая форма — когда в конверте есть `summary` или строки факта
    (`cycles[]` у К4, `presentations[]` у К5). Один предикат на оба контракта:
    разное определение признака у К4 и К5 приводило к тому, что конверт К5 с
    `presentations[]` и без `summary` уходил в логику прежней формы
    (аудит 2026-12-15, I-3).

    Args:
        summary: Разобранная сводка этапа (`None` — сводки в конверте нет).
        rows_count: Число строк факта в конверте.

    Returns:
        `True` — конверт ред. 2.7; `False` — прежняя форма (§4.3 п. 6).
    """
    return summary is not None or rows_count > 0


def _require_str(value: Any, field_name: str, *, max_len: int = MAX_ID_LEN) -> str:
    text = str(value).strip() if value is not None else ""
    if not text:
        raise PullValidationError(f"{field_name}: пустое значение")
    if len(text) > max_len:
        raise PullValidationError(
            f"{field_name}: длиннее {max_len} символов"
        )
    return text


def _optional_str(value: Any, *, max_len: int = 500) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:max_len]


def _parse_datetime(value: Any, field_name: str) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time(), tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as err:
        raise PullValidationError(
            f"{field_name}: не дата-время ({value!r})"
        ) from err
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _parse_date(value: Any, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as err:
        raise PullValidationError(f"{field_name}: не дата ({value!r})") from err


def _parse_decimal(
    value: Any, field_name: str, *, allow_negative: bool = False
) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as err:
        raise PullValidationError(
            f"{field_name}: не число ({value!r})"
        ) from err
    if not parsed.is_finite():
        raise PullValidationError(f"{field_name}: не число ({value!r})")
    if not allow_negative and parsed < 0:
        raise PullValidationError(f"{field_name}: отрицательное значение")
    return parsed


def _parse_int(value: Any, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError) as err:
        raise PullValidationError(
            f"{field_name}: не целое число ({value!r})"
        ) from err
    if not -32768 <= parsed <= 32767:
        raise PullValidationError(f"{field_name}: вне диапазона SmallInteger")
    return parsed


def _parse_count(value: Any, field_name: str) -> int:
    """Обязательный неотрицательный счётчик (§5.8.1: `waves_count` и др.)."""
    parsed = _parse_int(value, field_name)
    if parsed is None:
        raise PullValidationError(
            f"{field_name}: обязательный счётчик не передан (§5.8.1)"
        )
    if parsed < 0:
        raise PullValidationError(f"{field_name}: отрицательный счётчик")
    return parsed


def _require_list(body: dict[str, Any], key: str) -> list[Any]:
    value = body.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise PullValidationError(f"{key}: ожидался список")
    return value


def _require_dict(body: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise PullValidationError(f"{key}: ожидался объект")
    return value


def _str_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise PullValidationError(f"{field_name}: ожидался список строк")
    result: list[str] = []
    for element in value:
        text = _require_str(element, field_name, max_len=MAX_ID_LEN)
        result.append(text)
    return result


def parse_k3(body: dict[str, Any]) -> list[K3IncrementFact]:
    """Разобрать `increments` ответа К3 (статусы комплектов)."""
    facts: list[K3IncrementFact] = []
    for index, raw in enumerate(_require_list(body, "increments")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"increments[{index}]: ожидался объект")
        external_id = _require_str(raw.get("external_id"), "increments.external_id")
        status_raw = _require_str(raw.get("status"), "increments.status")
        try:
            status = IncrementStatus(status_raw)
        except ValueError as err:
            raise PullValidationError(
                f"increments[{index}].status: неизвестный статус {status_raw!r}"
            ) from err
        facts.append(
            K3IncrementFact(
                external_id=external_id,
                status=status,
                status_changed_at=_parse_datetime(
                    raw.get("status_changed_at"), "increments.status_changed_at"
                ),
                backlog_item_external_ids=_str_list(
                    raw.get("backlog_item_external_ids"),
                    "increments.backlog_item_external_ids",
                ),
            )
        )
    return facts


#: Предел кода раздела — §5.8.1 (`code` ≤ 20 символов, из К0-a).
K3_SECTION_CODE_MAX_LEN = 20


def _section_code(value: Any, field_name: str) -> str:
    """Код раздела строки покрытия: непустой, ≤ 20 символов (§5.8.1)."""
    return _require_str(value, field_name, max_len=K3_SECTION_CODE_MAX_LEN)


def _code_list(value: Any, field_name: str) -> list[str]:
    """Дедуплицированный список кодов с сохранением порядка (§5.8)."""
    codes: list[str] = []
    seen: set[str] = set()
    for element in _str_list(value, field_name):
        code = _section_code(element, field_name)
        if code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


def parse_k3_coverage(
    body: dict[str, Any],
) -> tuple[K3Coverage | None, list[str]]:
    """Разобрать отчёт о покрытии разделов ответа К3 (§5.8, §5.8.1).

    Разбор строгий там, где контракт однозначен, и терпимый там, где он
    молчит:

    - **отсутствие блока покрытия целиком** (`coverage_applied` нет в ответе)
      не отклоняет снимок: факты комплектов применяются, в диагностику
      попадает замечание. Причина — аддитивность: поле объявлено обязательным,
      но его отсутствие не искажает ни один факт К3, а отказ отключил бы
      синхронизацию статусов у стороны, ещё не выкатившей отчёт;
    - **внутренние противоречия** — отказ (`PullValidationError`):
      `coverage_applied=true` без `section_scope` или с пустым `section_scope`
      (`[]` — «область применена и пуста»; ГИП-4), `section_scope` не `null`
      при `coverage_applied=false`, `section_coverage` не
      `null` при `coverage_applied=false`, отрицательные счётчики,
      `has_gap` ≠ (`increments_count = 0`), нарушение правила §5.8.1 п. 4
      (`uncovered_sections` = множество кодов с `has_gap=true`) и **неполный
      `section_coverage`** — на код из эха `section_scope` нет строки покрытия:
      пропавший раздел не попал бы ни в один факт, и отчёт «все разделы
      покрыты» стал бы ложным успехом, ради устранения которого вводилась
      проверка П5;
    - **неизвестные, но не противоречивые данные** — диагностика без отказа:
      `section_state` вне `KNOWN_K3_SECTION_STATES`, повтор кода в
      `section_coverage`, код строки вне эха `section_scope`.

    `section_state` разбирается по `KNOWN_K3_SECTION_STATES` (§5.8.1 ред. 2.6:
    `active` | `archived` | `missing`). `missing` — **известное** состояние
    (К3-4 вариант (б): раздела нет в составе проекта) и потому проходит без
    диагностики; его различие с `archived` несёт сама строка факта, а арифметику
    покрытия (`has_gap`, `increments_count`, `waves_count`) по-прежнему считает
    СОД — приёмник ничего не пересчитывает.

    Args:
        body: Тело ответа К3.

    Returns:
        Пару «отчёт либо None» и «диагностика».

    Raises:
        PullValidationError: ответ противоречит §5.8 (снимок отклоняется).
    """
    if "coverage_applied" not in body:
        return None, [
            "отчёт о покрытии разделов (§5.8) в ответе не передан: "
            "покрытие не применено, разделы области не проверены"
        ]

    applied = body.get("coverage_applied")
    if not isinstance(applied, bool):
        raise PullValidationError(
            "coverage_applied: ожидалось true/false (§5.8)"
        )

    diagnostics: list[str] = []
    scope_raw = body.get("section_scope")
    scope = (
        None
        if scope_raw is None
        else _code_list(scope_raw, "section_scope")
    )
    if applied and scope is None:
        raise PullValidationError(
            "coverage_applied=true, но section_scope=null: покрытие не по чему "
            "считать (§5.8)"
        )
    if applied and not scope:
        # ГИП-4: конверт «область применена, и она пуста» самопротиворечив —
        # это ровно та двусмысленность «ничего не выпускаем / забыли передать»,
        # ради устранения которой вводилась П5. Симметрия с §5.2.1, где пустая
        # область в К2 отклоняется (`422`). СОД такое состояние не отдаёт:
        # `_scope_codes` трактует пустой перечень как «область не задана»
        # (`if not section_scope: return None`) и ветка `section_coverage`
        # уходит с `coverage_applied=false, section_scope=null`
        # (`k3_sets.py`, проверено по закоммиченной версии СОД), поэтому отказ
        # бьёт только по сторонним реализациям и по самому факту противоречия.
        raise PullValidationError(
            "coverage_applied=true, но section_scope=[] (пусто): область "
            "объявлена применённой и пустой одновременно — покрытие считать "
            "не по чему (§5.8, симметрично §5.2.1)"
        )
    if not applied and scope is not None:
        # Обратная несогласованность: эхо области есть (в том числе пустое
        # `[]`), а применённой области нет; `null` — единственный штатный
        # способ сказать «этап по всем разделам» (§5.8). В сообщении —
        # разобранный список (`_code_list`: коды нормализованы и
        # дедуплицированы, поэтому для входа `["АР","АР"]` видно `['АР']`);
        # сырое эхо остаётся в `spine_call_log.response_body`.
        raise PullValidationError(
            "coverage_applied=false, но section_scope передан "
            f"(разобрано как section_scope={scope!r}): область не применена — "
            "при `false` поле обязано быть `null` (§5.8)"
        )

    rows_raw = body.get("section_coverage")
    rows: list[K3SectionCoverage] | None = None
    if applied:
        if rows_raw is None:
            raise PullValidationError(
                "coverage_applied=true, но section_coverage=null: строки "
                "покрытия обязательны (§5.8)"
            )
        rows = []
        seen_codes: set[str] = set()
        for index, raw in enumerate(_require_list(body, "section_coverage")):
            if not isinstance(raw, dict):
                raise PullValidationError(
                    f"section_coverage[{index}]: ожидался объект"
                )
            code = _section_code(
                raw.get("code"), f"section_coverage[{index}].code"
            )
            if code in seen_codes:
                diagnostics.append(
                    f"section_coverage: код {code} повторяется — оставлены оба "
                    "факта, при отображении берётся первый"
                )
            seen_codes.add(code)
            if scope is not None and code not in scope:
                # Контракт этот случай не описывает: код вне эха области —
                # противоречие сторон. Факт сохраняем, случай называем.
                diagnostics.append(
                    f"section_coverage: код {code} не входит в section_scope "
                    "эха — строка сохранена как есть"
                )
            state = _require_str(
                raw.get("section_state"),
                f"section_coverage[{index}].section_state",
            )
            if state not in KNOWN_K3_SECTION_STATES:
                # Терпимость (ГИП-3 = «б», §2.3): неизвестное состояние не
                # отказ — факт покрытия сохраняется как есть, случай называется
                # в диагностике. Тот же приём, что в К5 у `severity`.
                diagnostics.append(
                    f"section_coverage: код {code}, неизвестный section_state "
                    f"{state!r} — сохранён как есть (§5.8.1)"
                )
            waves_count = _parse_count(
                raw.get("waves_count"),
                f"section_coverage[{index}].waves_count",
            )
            increments_count = _parse_count(
                raw.get("increments_count"),
                f"section_coverage[{index}].increments_count",
            )
            accepted_count = _parse_count(
                raw.get("accepted_count"),
                f"section_coverage[{index}].accepted_count",
            )
            has_gap = raw.get("has_gap")
            if not isinstance(has_gap, bool):
                raise PullValidationError(
                    f"section_coverage[{index}].has_gap: ожидалось true/false "
                    "(§5.8.1)"
                )
            if has_gap != (increments_count == 0):
                # §5.8.1: `has_gap` ⇔ `increments_count = 0` — не производная
                # интерпретация, а правило счёта контракта.
                raise PullValidationError(
                    f"section_coverage[{index}]: has_gap={has_gap} при "
                    f"increments_count={increments_count} — нарушено правило "
                    "§5.8.1 (`has_gap` ⇔ `increments_count = 0`)"
                )
            rows.append(
                K3SectionCoverage(
                    code=code,
                    section_state=state,
                    waves_count=waves_count,
                    increments_count=increments_count,
                    accepted_count=accepted_count,
                    has_gap=has_gap,
                )
            )
    elif rows_raw is not None:
        raise PullValidationError(
            "coverage_applied=false, но section_coverage не null: покрытие "
            "не считается — строк не должно быть (§5.8)"
        )

    uncovered_raw = body.get("uncovered_sections")
    uncovered: list[str] = []
    seen_uncovered: set[str] = set()
    for element in _str_list(uncovered_raw, "uncovered_sections"):
        code = _section_code(element, "uncovered_sections")
        if code not in seen_uncovered:
            seen_uncovered.add(code)
            uncovered.append(code)

    out_of_scope = _parse_count(
        body.get("out_of_scope_waves"), "out_of_scope_waves"
    )

    coverage = K3Coverage(
        coverage_applied=applied,
        section_scope=scope,
        section_coverage=rows,
        uncovered_sections=uncovered,
        out_of_scope_waves=out_of_scope,
        diagnostics=diagnostics,
    )

    if not applied and coverage.uncovered_sections:
        raise PullValidationError(
            "coverage_applied=false, но uncovered_sections не пуст: без "
            "применённой области расхождений быть не может (§5.8)"
        )

    gapped = coverage.gapped_codes
    if set(gapped) != set(coverage.uncovered_sections):
        raise PullValidationError(
            "uncovered_sections не совпадает с разделами, где has_gap=true "
            "(§5.8.1 п. 4): в uncovered_sections лишние "
            f"{sorted(set(coverage.uncovered_sections) - set(gapped))}, "
            f"пропущены {sorted(set(gapped) - set(coverage.uncovered_sections))}"
        )

    # Полнота строк покрытия (П5). Проверка односторонняя выше — «каждый код
    # строки входит в эхо» — пропуск строки по коду из эха не ловила: раздел
    # не попадал ни в один факт, а отчёт выглядел полным. Здесь обратное
    # направление: на каждый код эха обязана быть строка. Отказ, а не
    # диагностика: дыра в покрытии — искажение отчёта, а не шумный факт.
    # `scope` здесь гарантированно непуст: `null` отсечён выше (ветка
    # `applied and scope is None`), пустое эхо — тоже (ветка `applied and not
    # scope`), поэтому проверка полноты — это ровно `if applied`.
    if applied and scope:
        covered_codes = {row.code for row in rows or ()}
        missing = [code for code in scope if code not in covered_codes]
        if missing:
            raise PullValidationError(
                "section_coverage неполон: в section_scope эха "
                f"{len(scope)} раздел(ов), строк покрытия нет для {missing} — "
                "пропущенный раздел не попал бы ни в один факт, отчёт о "
                "покрытии недостоверен (§5.8, §5.8.1 п. 4)"
            )
    return coverage, diagnostics


#: Маркеры неполноты, которые СОД может положить в конверт К4. Имена — из
#: аудита 2026-12-15; в ред. 2.7 `not_implemented` — перечень строк, а
#: `approximation`/`basis` переехали в `summary` (§4.1).
K4_MARKER_KEYS = ("not_implemented", "approximation", "basis")
#: Блоки, куда маркеры кладут вложенно (`{"meta": {"not_implemented": true}}`).
#: `summary` — контейнер ред. 2.7: без него `approximation: true` из сводки не
#: виден, и приближение показалось бы точным числом (§4.3 п. 4).
K4_MARKER_CONTAINERS = ("meta", "markers", "data_state", "completeness", "summary")
#: Группы данных К4 в отчёте о неполноте (порядок = приоритет для UI).
K4_DATA_GROUPS = ("burnup", "increments", "norm_hours", "plan_deviation", "forecast")
#: Без любой из этих групп конверт не содержит факта скорости — это не «ok».
K4_CORE_GROUPS = frozenset({"burnup", "increments", "norm_hours"})
#: Ядро данных конверта ред. 2.7 (§4.1): строки циклов и/или сводка этапа.
#: Burn-up, прогноз и отклонение в ядро не входят: их отдача объявлена
#: остатком Ф2.2 и перечислена в `not_implemented[]`, а не отсутствует молча.
#: Служит сторожем ветки `complete`: нет ядра — снимок `partial` (аудит
#: 2026-12-15, I-2), остальные пробелы перечисляются в причине.
K4_CORE_GROUPS_REV_27 = frozenset({"cycles", "speed_summary"})


def _compact_json(value: Any, *, max_len: int = 300) -> str:
    """Компактный JSON-текст маркера (для dict/list незнакомой формы)."""
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):  # pragma: no cover - защита от экзотики
        text = str(value)
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def _marker_text(value: Any) -> str | None:
    """Текст маркера из любой разумной формы.

    `None` — маркера нет; `""` — маркер есть, но без пояснения; иначе —
    человекочитаемый текст (у `dict` берётся `reason`/`note`/`message`,
    иначе компактный JSON).
    """
    if value is None or value is False:
        return None
    if value is True:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("reason", "note", "message", "detail", "description", "text"):
            if key in value:
                text = _marker_text(value[key])
                if text is not None:
                    return text
        return _compact_json(value)
    if isinstance(value, list | tuple):
        parts = [text for text in map(_marker_text, value) if text]
        return "; ".join(parts)
    return str(value).strip()


def _read_pull_markers(body: dict[str, Any]) -> dict[str, str]:
    """Собрать маркеры неполноты pull-конверта (К4/К5).

    Читаются ключи верхнего уровня и одноимённые во вложенных блоках
    `K4_MARKER_CONTAINERS`; `status`/`state` = `not_implemented` тоже
    считается маркером (СОД может сообщить о нереализованности так).
    Общая функция для К4 и К5: ред. 2.7 — действующая редакция контракта
    (схемы §4.1/§4.2), но форма маркера всё равно не зашивается — прежняя
    форма конверта поддерживается по §4.3 п. 6, а контейнеры совпадают.

    **Пустой перечень — не маркер.** `not_implemented: []` — контрактное
    «весь предмет обмена отдаётся» (§4.3 п. 2), а не «СОД реализовал частично»:
    пустой список/строка/объект пропускается, и `not_implemented` в
    `K4Completeness` остаётся `False` у полного конверта (аудит 2026-12-15, I-1).
    """
    scopes: list[dict[str, Any]] = [body]
    for container in K4_MARKER_CONTAINERS:
        nested = body.get(container)
        if isinstance(nested, dict):
            scopes.append(nested)
    found: dict[str, str] = {}
    for scope in scopes:
        for key in K4_MARKER_KEYS:
            if key in found:
                continue
            value = scope.get(key)
            if isinstance(value, list | tuple | dict | str) and not value:
                # Пустой перечень/строка/объект = «всё отдаётся»: маркера нет.
                continue
            text = _marker_text(value)
            if text is not None:
                found[key] = text
        for key in ("status", "state"):
            value = scope.get(key)
            if not isinstance(value, str):
                continue
            normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
            if normalized == "not_implemented":
                found.setdefault("not_implemented", "")
    return found


def k4_missing_groups(snapshot: K4Snapshot) -> tuple[str, ...]:
    """Группы данных, которых в снимке К4 не было (для причины и для UI).

    Для конверта ред. 2.7 отсутствие burn-up, прогноза и отклонения — не
    пробел: эти величины объявлены в `not_implemented[]`, и объявленное не
    считается отсутствующим молча (§4.1, §4.3 п. 5).
    """
    if snapshot.is_revision_27:
        return _k4_missing_groups_rev_27(snapshot)
    missing: list[str] = []
    if not snapshot.burnup:
        missing.append("burnup")
    if not snapshot.increments:
        missing.append("increments")
    if snapshot.norm_hours_accepted is None and snapshot.norm_hours_total is None:
        missing.append("norm_hours")
    if (
        snapshot.plan_deviation_norm_hours is None
        and snapshot.plan_deviation_days is None
    ):
        missing.append("plan_deviation")
    if (
        snapshot.forecast_acceptance_date is None
        and snapshot.forecast_generated_at is None
    ):
        missing.append("forecast")
    return tuple(missing)


def _k4_missing_groups_rev_27(snapshot: K4Snapshot) -> tuple[str, ...]:
    """Группы конверта ред. 2.7, которых нет и которые СОД не объявил."""
    declared = {item.field for item in snapshot.not_implemented}
    missing: list[str] = []
    if not snapshot.cycles:
        missing.append("cycles")
    if (
        snapshot.summary is None
        or snapshot.summary.norm_hours_cycles_with_acceptance is None
    ):
        missing.append("speed_summary")
    if not snapshot.burnup and "burn_up" not in declared:
        missing.append("burnup")
    if (
        snapshot.plan_deviation_norm_hours is None
        and snapshot.plan_deviation_days is None
        and "plan_deviation" not in declared
    ):
        missing.append("plan_deviation")
    if (
        snapshot.forecast_acceptance_date is None
        and snapshot.forecast_generated_at is None
        and "forecast" not in declared
    ):
        missing.append("forecast")
    return tuple(missing)


def _declared_reason(
    declared: list[SpineNotImplementedItem], contract: str
) -> str:
    """Причина для человека из `not_implemented[]` (§4.1/§4.2).

    Текст `reason` показывается как объяснение СОД и машиной не парсится.
    """
    parts = [
        f"{item.field} ({item.reason})" if item.reason else item.field
        for item in declared
    ]
    return (
        f"СОД объявил часть предмета {contract} неотдаваемой "
        f"(not_implemented): " + "; ".join(parts)
    )


def _k4_rev_27_is_empty(snapshot: K4Snapshot) -> bool:
    """Снимок ред. 2.7 без единого факта: «данных ещё нет», а не ноль (§4.5)."""
    if snapshot.cycles:
        return False
    summary = snapshot.summary
    if summary is None:
        return True
    return (
        not summary.cycles_total
        and not summary.increments_count
        and not summary.norm_hours_cycles_with_acceptance
    )


def k4_completeness(
    snapshot: K4Snapshot, markers: dict[str, str] | None = None
) -> K4Completeness:
    """Состояние полноты снимка К4 и причина для человека.

    Правило не опирается на конкретный набор ключей конверта: «пусто» — когда
    нет ни одной группы из ядра данных, «частично» — когда СОД сам пометил
    данные (`not_implemented`/`approximation`), остальное — «полно».

    Для конверта ред. 2.7 (Г-1…Г-3 записки `sod_spine_enable.md`, §4.1):
    ядро — `cycles[]` и `summary`; признак неполноты — **наличие**
    `not_implemented[]`, а `summary.approximation: true` — не признак
    неполноты, а пометка базы расчёта (§4.3 п. 2, §4.5): она сохраняется и
    показывается, но не превращает полноценный конверт в «частичный».
    """
    markers = dict(markers or {})
    declared = list(snapshot.not_implemented)
    declared_fields = tuple(item.field for item in declared)
    missing = k4_missing_groups(snapshot)
    not_implemented = "not_implemented" in markers
    approximation = markers.get("approximation")
    marker_text = (markers.get("not_implemented") or "").strip()

    if snapshot.is_revision_27:
        return _k4_completeness_rev_27(
            snapshot,
            markers=markers,
            missing=missing,
            declared=declared,
            declared_fields=declared_fields,
        )

    has_core = not K4_CORE_GROUPS.issubset(missing)
    if not has_core:
        if not_implemented:
            reason = marker_text or (
                "СОД сообщил, что К4 у него ещё не реализован (not_implemented): "
                "данных скорости пока нет"
            )
            state = K4_STATE_NOT_IMPLEMENTED
        else:
            reason = (
                "СОД вернул конверт К4 без данных: нет ни burn-up, "
                "ни нормо-часов — это не нулевой факт, а отсутствие данных"
            )
            state = K4_STATE_EMPTY
        return K4Completeness(
            state=state, reason=reason, markers=markers, missing=missing
        )

    if not_implemented or approximation is not None:
        if marker_text:
            reason = marker_text
        elif approximation is not None:
            reason = (
                "СОД помечает данные К4 как приблизительные"
                + (f": {approximation}" if approximation else "")
            )
        else:
            reason = "СОД сообщил, что К4 реализован частично (not_implemented)"
        if missing:
            reason = f"{reason}; нет групп данных: {', '.join(missing)}"
        return K4Completeness(
            state=K4_STATE_PARTIAL, reason=reason, markers=markers, missing=missing
        )

    basis = markers.get("basis")
    return K4Completeness(
        state=K4_STATE_COMPLETE,
        reason=f"источник чисел по сообщению СОД: {basis}" if basis else None,
        markers=markers,
        missing=missing,
    )


def _rev_27_declared_incomplete(
    markers: dict[str, str], summary: Any
) -> bool:
    """Объявил ли СОД неполноту вне перечня `not_implemented[]` (§4.3 п. 5, п. 6).

    Штатный признак неполноты ред. 2.7 — непустой `not_implemented[]`; пустой
    перечень маркером не считается (`_read_pull_markers`). Но объявленное
    нельзя и терять: булев/строчный `not_implemented` прежней формы и пометка
    `approximation` верхнего уровня **без** `summary` — тоже сообщение о
    неполноте, а не шум. `summary.approximation` сюда не входит: по §4.3 п. 2
    это база расчёта, а не частичность.
    """
    if "not_implemented" in markers:
        return True
    return summary is None and "approximation" in markers


def _k4_completeness_rev_27(
    snapshot: K4Snapshot,
    *,
    markers: dict[str, str],
    missing: tuple[str, ...],
    declared: list[SpineNotImplementedItem],
    declared_fields: tuple[str, ...],
) -> K4Completeness:
    """Полнота конверта К4 ред. 2.7 (§4.1, §4.3, §4.5)."""
    summary = snapshot.summary
    basis = (summary.basis if summary is not None else None) or markers.get("basis")
    notes: list[str] = []
    if basis:
        notes.append(f"источник чисел по сообщению СОД: {basis}")
    if summary is not None and summary.approximation:
        notes.append(
            "нормо-часы — объём циклов с приёмкой (приближение), "
            "а не принятые нормо-часы"
        )
        # Пояснение для UI: булев `approximation: true` сам текста не несёт.
        if not markers.get("approximation"):
            markers["approximation"] = (
                "база расчёта — объём циклов с приёмкой, а не принятые "
                "нормо-часы"
            )
    note_text = "; ".join(notes)

    if _k4_rev_27_is_empty(snapshot):
        return K4Completeness(
            state=K4_STATE_EMPTY,
            reason=(
                "СОД отдал снимок К4 ред. 2.7 без фактов: у этапа нет ни "
                "циклов, ни комплектов — «данных ещё нет», а не нулевая "
                "скорость"
            ),
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    if declared or _rev_27_declared_incomplete(markers, summary):
        if declared:
            reason = _declared_reason(declared, "К4")
        else:
            marker_text = (markers.get("not_implemented") or "").strip()
            approximation = markers.get("approximation") or ""
            reason = marker_text or (
                f"СОД помечает данные К4 как приблизительные: {approximation}"
                if approximation
                else "СОД сообщил, что К4 реализован частично (not_implemented)"
            )
        if note_text:
            reason = f"{reason}; {note_text}"
        if missing:
            reason = f"{reason}; нет групп данных: {', '.join(missing)}"
        return K4Completeness(
            state=K4_STATE_PARTIAL,
            reason=reason,
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    # Непустой `missing` при пустом `not_implemented[]` — не «всё хорошо»: СОД
    # не объявил пробел, а данные не пришли (§4.3 п. 5). Ядро конверта
    # (`K4_CORE_GROUPS_REV_27`) без строк или сводки — это не `complete`;
    # остальные недостающие группы перечисляются в причине явно.
    core_missing = sorted(K4_CORE_GROUPS_REV_27.intersection(missing))
    if core_missing:
        reason = (
            "в конверте К4 нет ядра данных: не пришли и не объявлены "
            f"в not_implemented: {', '.join(core_missing)} — снимок неполный, "
            "а не «всё хорошо»"
        )
        if note_text:
            reason = f"{reason}; {note_text}"
        rest = [group for group in missing if group not in core_missing]
        if rest:
            reason = f"{reason}; нет групп данных: {', '.join(rest)}"
        return K4Completeness(
            state=K4_STATE_PARTIAL,
            reason=reason,
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    if missing:
        absent = f"нет групп данных: {', '.join(missing)}"
        note_text = f"{note_text}; {absent}" if note_text else absent

    return K4Completeness(
        state=K4_STATE_COMPLETE,
        reason=note_text or None,
        markers=markers,
        missing=missing,
        not_implemented_fields=declared_fields,
    )


def _parse_not_implemented(body: dict[str, Any]) -> list[SpineNotImplementedItem]:
    """Прочитать `not_implemented[]` конверта К4/К5 (§4.1).

    Перечень — схема ред. 2.7. Признак неполноты читается терпимо: конверт
    старой формы мог нести `not_implemented` булевым или строкой — такие
    формы остаются маркером (`K4_MARKER_KEYS`), а не перечнем полей.
    Неизвестное имя величины перечень не отклоняет: оно показывается
    человеку (§4.1, симметрично `section_state`).
    """
    raw = body.get("not_implemented")
    if not isinstance(raw, list | tuple):
        return []
    items: list[SpineNotImplementedItem] = []
    for entry in raw:
        if isinstance(entry, dict):
            field = _optional_str(entry.get("field")) or ""
            reason = _optional_str(entry.get("reason"), max_len=1000)
            if field or reason:
                items.append(
                    SpineNotImplementedItem(field=field or "поле не названо",
                                            reason=reason)
                )
            continue
        text = _optional_str(entry, max_len=1000)
        if text:
            items.append(SpineNotImplementedItem(field=text, reason=None))
    return items


def _parse_k4_summary(body: dict[str, Any]) -> K4SpeedSummary | None:
    """Прочитать `summary` снимка К4 ред. 2.7 (§4.1)."""
    raw = _require_dict(body, "summary")
    if raw is None:
        return None
    approximation = raw.get("approximation")
    return K4SpeedSummary(
        approximation=bool(approximation),
        basis=_optional_str(raw.get("basis"), max_len=200),
        cycles_total=_parse_int(raw.get("cycles_total"), "summary.cycles_total"),
        cycles_accepted=_parse_int(
            raw.get("cycles_accepted"), "summary.cycles_accepted"
        ),
        increments_count=_parse_int(
            raw.get("increments_count"), "summary.increments_count"
        ),
        accepted_increments_count=_parse_int(
            raw.get("accepted_increments_count"),
            "summary.accepted_increments_count",
        ),
        unassigned_cycles=_parse_int(
            raw.get("unassigned_cycles"), "summary.unassigned_cycles"
        ),
        norm_hours_cycles_with_acceptance=_parse_decimal(
            raw.get("norm_hours_cycles_with_acceptance"),
            "summary.norm_hours_cycles_with_acceptance",
        ),
        norm_hours_per_accepted_cycle=_parse_decimal(
            raw.get("norm_hours_per_accepted_cycle"),
            "summary.norm_hours_per_accepted_cycle",
        ),
    )


def _parse_k4_cycles(body: dict[str, Any]) -> list[K4CycleRow]:
    """Прочитать `cycles[]` снимка К4 ред. 2.7 (§4.1)."""
    cycles: list[K4CycleRow] = []
    for index, raw in enumerate(_require_list(body, "cycles")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"cycles[{index}]: ожидался объект")
        cycles.append(
            K4CycleRow(
                wave_id=_parse_int(raw.get("wave_id"), f"cycles[{index}].wave_id"),
                wave_number=_parse_int(
                    raw.get("wave_number"), f"cycles[{index}].wave_number"
                ),
                wave_status=_optional_str(raw.get("wave_status"), max_len=100),
                increments_count=_parse_int(
                    raw.get("increments_count"),
                    f"cycles[{index}].increments_count",
                ),
                accepted_increments_count=_parse_int(
                    raw.get("accepted_increments_count"),
                    f"cycles[{index}].accepted_increments_count",
                ),
                tasks_count=_parse_int(
                    raw.get("tasks_count"), f"cycles[{index}].tasks_count"
                ),
                norm_hours=_parse_decimal(
                    raw.get("norm_hours"), f"cycles[{index}].norm_hours"
                ),
                is_accepted=(
                    raw.get("is_accepted")
                    if isinstance(raw.get("is_accepted"), bool)
                    else None
                ),
                norm_hours_cycles_with_acceptance=_parse_decimal(
                    raw.get("norm_hours_cycles_with_acceptance"),
                    f"cycles[{index}].norm_hours_cycles_with_acceptance",
                ),
            )
        )
    return cycles


def parse_k4(body: dict[str, Any]) -> K4Snapshot:
    """Разобрать снимок К4: конверт ред. 2.7 (§4.1) и прежнюю форму.

    Читаются **оба** набора: `summary`/`cycles[]`/`not_implemented[]`
    (ред. 2.7) и прежние `burnup`/`increments`/`norm_hours_*`/
    `plan_deviation_*`/`forecast`. Неизвестные поля игнорируются — снимок из-за
    них не отклоняется (§4.6).
    """
    snapshot = K4Snapshot()
    snapshot.summary = _parse_k4_summary(body)
    snapshot.cycles = _parse_k4_cycles(body)
    snapshot.not_implemented = _parse_not_implemented(body)
    forecast = _require_dict(body, "forecast")
    if forecast is not None:
        snapshot.forecast_acceptance_date = _parse_date(
            forecast.get("acceptance_date"), "forecast.acceptance_date"
        )
        snapshot.forecast_generated_at = _parse_datetime(
            forecast.get("generated_at"), "forecast.generated_at"
        )
    for index, raw in enumerate(_require_list(body, "burnup")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"burnup[{index}]: ожидался объект")
        accepted = _parse_decimal(
            raw.get("accepted_norm_hours"), f"burnup[{index}].accepted_norm_hours"
        )
        total = _parse_decimal(
            raw.get("total_norm_hours"), f"burnup[{index}].total_norm_hours"
        )
        snapshot.burnup.append(
            K4BurnupSection(
                section_code=_require_str(
                    raw.get("section_code"), f"burnup[{index}].section_code"
                ),
                accepted_norm_hours=accepted or Decimal("0"),
                total_norm_hours=total or Decimal("0"),
            )
        )
    for index, raw in enumerate(_require_list(body, "increments")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"increments[{index}]: ожидался объект")
        accepted = _parse_decimal(
            raw.get("norm_hours_accepted"),
            f"increments[{index}].norm_hours_accepted",
        )
        snapshot.increments.append(
            K4IncrementNorm(
                external_id=_require_str(
                    raw.get("external_id"), f"increments[{index}].external_id"
                ),
                norm_hours_accepted=accepted or Decimal("0"),
            )
        )
    snapshot.norm_hours_accepted = _parse_decimal(
        body.get("norm_hours_accepted"), "norm_hours_accepted"
    )
    snapshot.norm_hours_total = _parse_decimal(
        body.get("norm_hours_total"), "norm_hours_total"
    )
    snapshot.plan_deviation_norm_hours = _parse_decimal(
        body.get("plan_deviation_norm_hours"),
        "plan_deviation_norm_hours",
        allow_negative=True,
    )
    snapshot.plan_deviation_days = _parse_int(
        body.get("plan_deviation_days"), "plan_deviation_days"
    )
    # Маркеры неполноты читаются всегда: даже полный конверт может нести
    # `approximation`/`basis`, а пустой обязан получить причину, а не «ok».
    snapshot.completeness = k4_completeness(snapshot, _read_pull_markers(body))
    return snapshot


#: Имена контейнеров, под которыми СОД может прислать перечень предъявлений
#: К5. Перечень полей конверта К5 контрактом **не** enumerated (ред. 2.7 не
#: ратифицирована), поэтому имя ключа с перечнем не зашивается: сначала
#: пробуются известные имена, затем любой список объектов, похожих на строку
#: предъявления (`K5_ROW_HINTS`). Порядок — от наиболее вероятного к общему.
K5_CONTAINER_KEYS = (
    "presentations",
    "protocols",
    "presentation_outcomes",
)
#: Общие имена (`items`, `results`) сюда намеренно **не** входят: `items` —
#: это чаще состав, а не исходы предъявлений, и приём такого списка за факты
#: выдумывал бы предъявления из чужого перечня (аудит 2026-12-15, I2).
#: Перечень под общим именем читается только эвристикой по признакам строки.
K5_WRAPPER_KEYS = ("data", "payload", "result")
#: Признаки строки предъявления: по ним перечень распознаётся и под незнакомым
#: именем ключа (схема К5 ещё не зафиксирована). Нужны оба: контракт требует и
#: `external_id`, и `outcome`, поэтому список без них — чужой список, а не
#: «перечень под другим именем».
K5_ROW_HINTS = ("external_id", "outcome")
#: Предел вложенности обёрток вида `{"data": {"presentations": [...]}}`.
K5_MAX_NESTING = 2
#: Группа данных К5 в отчёте о неполноте (для причины и для UI).
K5_DATA_GROUP = "presentations"


def _is_k5_row(value: Any) -> bool:
    """Похож ли объект на строку предъявления (оба признака строки)."""
    return isinstance(value, dict) and all(
        hint in value for hint in K5_ROW_HINTS
    )


def _k5_nested_rows(
    value: dict[str, Any], path: str, depth: int = 1
) -> tuple[list[Any], str] | None:
    """Найти перечень предъявлений внутри объекта-обёртки.

    Конверт вида `{"data": {"presentations": [...]}}` — та же терпимость, что и
    к имени ключа: вложенность не должна превращать данные в отказ (аудит
    2026-12-15, I1). Порядок обхода: сначала известные имена контейнеров, затем
    обёртки, затем любой список, все элементы которого похожи на строку.

    Args:
        value: Объект-обёртка, внутри которого ищется перечень.
        path: Путь до объекта (для имени контейнера в диагностике).
        depth: Текущая глубина вложенности.

    Returns:
        Пару «строки + путь контейнера» либо `None`, если перечня нет.
    """
    keys = (*K5_CONTAINER_KEYS, *K5_WRAPPER_KEYS)
    remainder = [key for key in value if key not in keys]
    for key in (*keys, *remainder):
        if key not in value:
            continue
        item = value[key]
        here = f"{path}.{key}"
        if key in K5_CONTAINER_KEYS:
            if item is None:
                return [], here
            if isinstance(item, list):
                return item, here
            if isinstance(item, dict):
                if _is_k5_row(item):
                    return [item], here
                if depth < K5_MAX_NESTING:
                    found = _k5_nested_rows(item, here, depth + 1)
                    if found is not None:
                        return found
            continue
        # Обёртка (`data`/`payload`/`result`) сама строкой быть не может.
        if isinstance(item, list):
            if item and all(_is_k5_row(row) for row in item):
                return item, here
            continue
        if isinstance(item, dict) and depth < K5_MAX_NESTING:
            found = _k5_nested_rows(item, here, depth + 1)
            if found is not None:
                return found
    return None


def _k5_rows(body: dict[str, Any]) -> tuple[list[Any], str | None]:
    """Перечень предъявлений конверта К5 и имя контейнера (терпимый разбор).

    Терпимость здесь не «прощает мусор», а следует правилу контракта: пока
    перечень полей К5 не enumerated, приёмник не вправе отвергать конверт из-за
    имени ключа. Поэтому:

    - известные имена — из `K5_CONTAINER_KEYS` (значение `null` — «перечня
      нет», это пусто, а не ошибка);
    - одиночный объект вместо списка читается как строка только при признаках
      строки (`K5_ROW_HINTS`); иначе это обёртка, и перечень ищется внутри её
      значений (`data`/`payload`/`result` и просто вложенный объект);
    - иначе ищется любой список объектов, каждый из которых несёт `external_id`
      и `outcome`, — имя ключа уходит в диагностику, а не в отказ;
    - значение известного ключа неверного типа (`presentations: "нет"`) —
      по-прежнему отказ: это уже испорченный конверт, а не чужое имя поля;
    - перечня нет вовсе — `([], None)`: пустой снимок с причиной, а не отказ
      (иначе данные из вложенного конверта теряются целиком).

    Returns:
        Пару «строки ответа» и «имя контейнера либо None, если перечня нет».

    Raises:
        PullValidationError: значение известного контейнера не список/объект.
    """
    for key in K5_CONTAINER_KEYS:
        if key not in body:
            continue
        value = body[key]
        if value is None:
            return [], key
        if isinstance(value, list):
            return value, key
        if isinstance(value, dict):
            if _is_k5_row(value):
                return [value], key
            found = _k5_nested_rows(value, key)
            return found if found is not None else ([], key)
        raise PullValidationError(f"{key}: ожидался список")
    for key in K5_WRAPPER_KEYS:
        if key not in body:
            continue
        value = body[key]
        if isinstance(value, dict):
            found = _k5_nested_rows(value, key)
            if found is not None:
                return found
        elif (
            isinstance(value, list)
            and value
            and all(_is_k5_row(item) for item in value)
        ):
            return value, key
    for key, value in body.items():
        if key in K5_CONTAINER_KEYS or key in K5_WRAPPER_KEYS:
            continue
        if not isinstance(value, list) or not value:
            continue
        # Общий список (`items`, `results`, чужое имя) — только при полном
        # совпадении с признаками строки: иначе это чужой перечень, а не факты.
        if all(_is_k5_row(item) for item in value):
            return value, key
    return [], None


#: Поля `summary` снимка К5 ред. 2.7 (§4.2) — сводка этапа.
K5_SUMMARY_KEYS = (
    "presentations_total",
    "presentations_with_outcome",
    "presentations_without_outcome",
    "increments_with_outcome",
    "increments_accepted",
    "increments_accepted_with_remarks",
    "increments_rejected",
)


def _parse_k5_summary(body: dict[str, Any]) -> dict[str, int | None] | None:
    """Прочитать `summary` снимка К5 ред. 2.7 (§4.2)."""
    raw = _require_dict(body, "summary")
    if raw is None:
        return None
    return {
        key: _parse_int(raw.get(key), f"summary.{key}")
        for key in K5_SUMMARY_KEYS
    }


def k5_completeness(
    presentations: list[K5Presentation],
    markers: dict[str, str] | None = None,
    *,
    declared: list[SpineNotImplementedItem] | None = None,
    summary: dict[str, int | None] | None = None,
    revision_27: bool | None = None,
) -> K4Completeness:
    """Состояние полноты снимка К5 и причина для человека.

    Правило не опирается на конкретный набор ключей конверта (его в контракте
    нет): «пусто» — перечень предъявлений пуст, «не реализовано» — СОД сам
    объявил это маркером `not_implemented`, «частично» — СОД пометил данные
    (`not_implemented`/`approximation`), остальное — «полно». `basis`
    сохраняется и в полном конверте: это пояснение источника, а не оговорка.

    Для конверта ред. 2.7 (§4.2): пустой перечень — не «источника нет», а
    «протоколы ещё без исходов» — так их и считает СОД
    (`presentations_without_outcome`); неполнота — **наличие**
    `not_implemented[]`, а не сам факт маркера. Признак новой формы —
    общий с К4 (`is_revision_27_form`): сводка **или** строки факта, поэтому
    конверт К5 с `presentations[]` без `summary` не уходит в логику прежней
    формы (аудит 2026-12-15, I-3).
    """
    markers = dict(markers or {})
    declared = list(declared or [])
    declared_fields = tuple(item.field for item in declared)
    not_implemented = "not_implemented" in markers
    approximation = markers.get("approximation")
    marker_text = (markers.get("not_implemented") or "").strip()
    missing = () if presentations else (K5_DATA_GROUP,)

    if revision_27 is None:
        revision_27 = is_revision_27_form(summary, len(presentations))
    if revision_27:
        return _k5_completeness_rev_27(
            presentations,
            markers=markers,
            missing=missing,
            declared=declared,
            declared_fields=declared_fields,
            summary=summary,
        )

    if not presentations:
        if not_implemented:
            reason = marker_text or (
                "СОД сообщил, что К5 у него ещё не реализован "
                "(not_implemented): предъявлений пока нет"
            )
            state = K5_STATE_NOT_IMPLEMENTED
        else:
            reason = (
                "СОД вернул конверт К5 без предъявлений: это отсутствие данных, "
                "а не факт «предъявлений не было»"
            )
            state = K5_STATE_EMPTY
        return K4Completeness(
            state=state,
            reason=reason,
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    if not_implemented or approximation is not None:
        if marker_text:
            reason = marker_text
        elif approximation is not None:
            reason = (
                "СОД помечает данные К5 как приблизительные"
                + (f": {approximation}" if approximation else "")
            )
        else:
            reason = "СОД сообщил, что К5 реализован частично (not_implemented)"
        return K4Completeness(
            state=K5_STATE_PARTIAL,
            reason=reason,
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    basis = markers.get("basis")
    return K4Completeness(
        state=K5_STATE_COMPLETE,
        reason=f"основание по сообщению СОД: {basis}" if basis else None,
        markers=markers,
        missing=missing,
        not_implemented_fields=declared_fields,
    )


def _k5_completeness_rev_27(
    presentations: list[K5Presentation],
    *,
    markers: dict[str, str],
    missing: tuple[str, ...],
    declared: list[SpineNotImplementedItem],
    declared_fields: tuple[str, ...],
    summary: dict[str, int | None] | None,
) -> K4Completeness:
    """Полнота конверта К5 ред. 2.7 (§4.2, §4.3).

    `summary` может отсутствовать: новая форма определяется и по строкам
    `presentations[]` (`is_revision_27_form`). Тогда счётчиков нет, и причина
    говорит об этом прямо, а не выдаёт «—» за число.
    """
    counters_summary = summary or {}
    if not presentations:
        total = counters_summary.get("presentations_total")
        without = counters_summary.get("presentations_without_outcome")
        counters = (
            f"всего протоколов: {total if total is not None else '—'}, "
            f"без записанных исходов: {without if without is not None else '—'}"
        )
        return K4Completeness(
            state=K5_STATE_EMPTY,
            reason=(
                "СОД отдал сводку К5 ред. 2.7 без строк предъявлений: "
                f"протоколы ещё на согласовании ({counters}) — "
                "«данных ещё нет», а не «предъявлений не было»"
            ),
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    if declared or _rev_27_declared_incomplete(markers, summary):
        if declared:
            reason = _declared_reason(declared, "К5")
        else:
            marker_text = (markers.get("not_implemented") or "").strip()
            approximation = markers.get("approximation") or ""
            reason = marker_text or (
                f"СОД помечает данные К5 как приблизительные: {approximation}"
                if approximation
                else "СОД сообщил, что К5 реализован частично (not_implemented)"
            )
        basis = markers.get("basis")
        if basis:
            reason = f"{reason}; основание по сообщению СОД: {basis}"
        return K4Completeness(
            state=K5_STATE_PARTIAL,
            reason=reason,
            markers=markers,
            missing=missing,
            not_implemented_fields=declared_fields,
        )

    basis = markers.get("basis")
    return K4Completeness(
        state=K5_STATE_COMPLETE,
        reason=f"основание по сообщению СОД: {basis}" if basis else None,
        markers=markers,
        missing=missing,
        not_implemented_fields=declared_fields,
    )


@dataclass
class K5Snapshot:
    """Разобранный снимок К5 (предъявления + полнота конверта).

    Отдельный объект, а не второй элемент кортежа: вызовы `parse_k5` уже
    используются как `(presentations, diagnostics)`, а полноту обязан видеть
    и вызывающий сервис, и снимок pull (дефект «молча пустая панель»).
    """

    presentations: list[K5Presentation] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    #: Полнота конверта: пустой ответ не выдаётся за успешный факт.
    completeness: K4Completeness | None = None
    #: Сырые строки, из которых собраны `presentations` (индекс в индекс).
    #: Запись факта обязана брать источник отсюда, а не искать контейнер по
    #: имени повторно: иначе перечень под чужим именем распознаётся парсером,
    #: но пишется пустым фактом с неизменным хешем (аудит 2026-12-15, B1).
    rows: list[dict[str, Any]] = field(default_factory=list)
    #: Статусы предъявления по строкам (А/В/С документов и состояние
    #: комплекта/тома): наихудший статус комплекта считает СОД, приёмник его
    #: только принимает. Индекс в индекс с `rows`.
    statuses: list[Any] = field(default_factory=list)
    #: `summary` конверта ред. 2.7 (§4.2): счётчики этапа. `None` — конверт
    #: старой формы, счётчиков в нём не было.
    summary: dict[str, int | None] | None = None
    #: `not_implemented[]` как есть (§4.2): что СОД объявил неотдаваемым.
    not_implemented: list[SpineNotImplementedItem] = field(default_factory=list)

    @property
    def is_revision_27(self) -> bool:
        """Конверт новой формы — тем же признаком, что и у К4 (§4.2)."""
        return is_revision_27_form(self.summary, len(self.presentations))


def parse_k5_snapshot(body: dict[str, Any]) -> K5Snapshot:
    """Разобрать конверт К5 целиком: предъявления, диагностика, полнота.

    Разбор терпимый в двух направлениях, потому что перечень полей К5 ещё не
    зафиксирован контрактом:

    - имя контейнера перечня не зашито (`_k5_rows`) — незнакомое имя даёт
      диагностику, а не отказ;
    - неизвестная `severity` замечания трактуется как `minor` плюс диагностика
      (факты СОД не теряем). Неизвестный `outcome` — отказ: это не «чужое имя
      поля», а чужая правда о факте.

    Пустой конверт не является успехом: `completeness` получает состояние
    `empty`/`not_implemented` и причину для человека.

    Args:
        body: Тело ответа К5.

    Returns:
        Разобранный снимок с полнотой.

    Raises:
        PullValidationError: строка предъявления противоречит контракту.
    """
    snapshot = K5Snapshot()
    snapshot.summary = _parse_k5_summary(body)
    snapshot.not_implemented = _parse_not_implemented(body)
    rows, container = _k5_rows(body)
    if container is not None and container != "presentations":
        snapshot.diagnostics.append(
            f"перечень предъявлений пришёл под ключом {container!r} вместо "
            "'presentations': прочитан как есть (перечень полей К5 не "
            "зафиксирован контрактом)"
        )
    if container is None:
        snapshot.diagnostics.append(
            "перечня предъявлений в конверте К5 нет ни под одним известным "
            "ключом: конверт прочитан как пустой"
        )
    presentations: list[K5Presentation] = []
    raw_rows: list[dict[str, Any]] = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            raise PullValidationError(
                f"presentations[{index}]: ожидался объект"
            )
        raw_rows.append(raw)
        # Статусы А/В/С и промежуточные состояния комплекта/тома: разбор
        # терпимый (перечень полей контракта не ратифицирован), неопознанное
        # значение — диагностика, а не отказ. Отсутствие статусов не
        # превращается в «А»: это молчание источника, и оно видно в интерфейсе.
        statuses = parse_presentation_statuses(raw)
        snapshot.statuses.append(statuses)
        snapshot.diagnostics.extend(statuses.diagnostics)
        external_id = _require_str(
            raw.get("external_id"), f"presentations[{index}].external_id"
        )
        outcome_raw = _require_str(
            raw.get("outcome"), f"presentations[{index}].outcome"
        )
        try:
            outcome = PresentationOutcomeStatus(outcome_raw)
        except ValueError as err:
            raise PullValidationError(
                f"presentations[{index}].outcome: неизвестный исход "
                f"{outcome_raw!r}"
            ) from err
        remarks: list[K5Remark] = []
        for remark_index, remark in enumerate(
            _require_list(raw, "remarks")
        ):
            if not isinstance(remark, dict):
                raise PullValidationError(
                    f"presentations[{index}].remarks[{remark_index}]: "
                    "ожидался объект"
                )
            severity = (
                str(remark.get("severity") or "").strip().lower()
            )
            if severity not in {"blocking", "major", "minor"}:
                snapshot.diagnostics.append(
                    f"протокол {external_id}: неизвестная severity "
                    f"{severity!r} → трактуется как minor"
                )
                severity = "minor"
            remarks.append(
                K5Remark(
                    formulation=_optional_str(
                        remark.get("formulation"), max_len=1000
                    )
                    or "",
                    severity=severity,
                    external_id=_optional_str(
                        remark.get("external_id"), max_len=MAX_ID_LEN
                    ),
                    section_code=_optional_str(
                        remark.get("section_code"), max_len=50
                    ),
                    due_date=_parse_date(
                        remark.get("due_date"),
                        f"presentations[{index}].remarks.due_date",
                    ),
                    # «Открыто/снято» — объявленное поле контракта (§4.2):
                    # отсутствие признака не превращается в «снято».
                    is_open=(
                        remark.get("is_open")
                        if isinstance(remark.get("is_open"), bool)
                        else None
                    ),
                )
            )
        increments: list[K5PresentationIncrement] = []
        for inc_index, increment in enumerate(
            _require_list(raw, "increments")
        ):
            if not isinstance(increment, dict):
                raise PullValidationError(
                    f"presentations[{index}].increments[{inc_index}]: "
                    "ожидался объект"
                )
            inc_outcome: PresentationOutcomeStatus | None = None
            inc_outcome_raw = _optional_str(
                increment.get("outcome"), max_len=40
            )
            if inc_outcome_raw is not None:
                try:
                    inc_outcome = PresentationOutcomeStatus(inc_outcome_raw)
                except ValueError as err:
                    raise PullValidationError(
                        f"presentations[{index}].increments[{inc_index}]"
                        f".outcome: неизвестный исход {inc_outcome_raw!r}"
                    ) from err
            increments.append(
                K5PresentationIncrement(
                    external_id=_require_str(
                        increment.get("external_id"),
                        f"presentations[{index}].increments[{inc_index}]"
                        ".external_id",
                    ),
                    name=_optional_str(increment.get("name"), max_len=500),
                    outcome=inc_outcome,
                    set_status=_optional_str(
                        increment.get("set_status"), max_len=40
                    ),
                )
            )
        # Объявленное поле комплекта читается напрямую (Г-6): эвристика по
        # именам полей остаётся запасным путём, готовое значение сильнее
        # угаданного.
        declared_set_status = _optional_str(raw.get("set_status"), max_len=40)
        set_status = declared_set_status or (
            statuses.set_status.state
            if statuses.set_status is not None
            else None
        )
        presentations.append(
            K5Presentation(
                external_id=external_id,
                outcome=outcome,
                increment_external_id=_optional_str(
                    raw.get("increment_external_id"), max_len=MAX_ID_LEN
                ),
                presented_at=_parse_datetime(
                    raw.get("presented_at"),
                    f"presentations[{index}].presented_at",
                ),
                remarks=remarks,
                backlog_item_external_ids=_str_list(
                    raw.get("backlog_item_external_ids"),
                    f"presentations[{index}].backlog_item_external_ids",
                ),
                number=_parse_int(
                    raw.get("number"), f"presentations[{index}].number"
                ),
                set_status=set_status,
                increments=increments,
            )
        )
    snapshot.presentations = presentations
    snapshot.rows = raw_rows
    # Маркеры читаются всегда: полный конверт тоже может нести `approximation`
    # или `basis`, а пустой обязан получить причину, а не тихий «ok».
    snapshot.completeness = k5_completeness(
        presentations,
        _read_pull_markers(body),
        declared=snapshot.not_implemented,
        summary=snapshot.summary,
        revision_27=snapshot.is_revision_27,
    )
    return snapshot


def parse_k5(
    body: dict[str, Any],
) -> tuple[list[K5Presentation], list[str]]:
    """Разобрать `presentations` ответа К5 (совместимый вход прежних вызовов).

    Полнота конверта здесь не возвращается — её берут через
    `parse_k5_snapshot`; обёртка сохранена, чтобы не ломать существующих
    потребителей пары `(presentations, diagnostics)`.
    """
    snapshot = parse_k5_snapshot(body)
    return snapshot.presentations, snapshot.diagnostics


def new_request_id() -> str:
    """Идентификатор корреляции вызова (в журнал, не в payload)."""
    return uuid.uuid4().hex


# ----------------------------------------------------------------------
# К0-a / К0-b: зеркало состава разделов и пресет-образец (ред. 2.1 §3)
# ----------------------------------------------------------------------

#: Пределы полей К0-a/К0-b — дословно §3.1–§3.3 контракта.
K0_CODE_MAX_LEN = 20
K0_NAME_MAX_LEN = 255
K0_FULL_CODE_MAX_LEN = 100
K0_MARK_MAX_LEN = 10
K0_NOTE_MAX_LEN = 500
#: Предел `assigned_by_label` — отображаемое имя инициатора задания (§3.2).
K0_ASSIGNED_LABEL_MAX_LEN = 255


def _require_enum(enum_cls, value: Any, field_name: str):
    """Обязательное значение enum'а по строке; неизвестное — отказ."""
    text = _require_str(value, field_name)
    try:
        return enum_cls(text)
    except ValueError as err:
        raise PullValidationError(
            f"{field_name}: неизвестное значение {text!r}"
        ) from err


def _optional_enum(
    enum_cls, value: Any, field_name: str
) -> tuple[Any | None, str | None]:
    """Необязательное значение enum'а; отсутствие/`null`/`''` → «не задано».

    Поле `object_type` К0-a объявлено обязательным (§3.1), но живой прогон
    показал: СОД при незаполненном типе объекта присылал пустую строку, и
    ГИП отклонял **весь** состав проекта (§3.4). Разбор поэтому устойчив к
    трём формам «не задано»: поля нет, `null`, пустая строка. Две первые —
    штатное «не сообщили», третья — дефект стороны СОД, о котором пишем
    замечание в журнал. Неизвестное **непустое** значение остаётся отказом:
    это уже не «не задано», а чужая правда.

    Returns:
        Пару «значение либо None» и «замечание либо None».
    """
    if value is None:
        return None, None
    text = str(value).strip()
    if not text:
        return None, (
            f"{field_name}: пустая строка — трактуется как «не задано» (§3.1)"
        )
    try:
        return enum_cls(text), None
    except ValueError as err:
        raise PullValidationError(
            f"{field_name}: неизвестное значение {text!r}"
        ) from err


#: Замечание применения, когда тип объекта в снимке не задан: состав
#: применяется, а вторая половина ключа пресета (`(stage, object_type)`, §3.3)
#: остаётся неизвестной.
K0_OBJECT_TYPE_UNKNOWN = (
    "object_type не задан в снимке СОД: тип объекта проекта не обновлён, "
    "пресет по проекту недоступен (§3.1)"
)

#: Замечание применения, когда `preset_key` в снимке не задан (поле
#: отсутствует, `null` или пустая строка): состав проекта применяется, ключ
#: пресета остаётся неизвестным. Снимок не отклоняется — `preset_key`
#: информационное поле, состав проекта от него не зависит (§3.1).
K0_PRESET_KEY_UNKNOWN = (
    "preset_key не задан в снимке СОД: пресет по проекту неизвестен, "
    "состав применён (§3.1)"
)


def _optional_text(
    value: Any, field_name: str, *, max_len: int = MAX_ID_LEN
) -> tuple[str | None, str | None]:
    """Необязательный текст; отсутствие/`null`/`''` → «значения нет».

    Та же семантика, что у `_optional_enum`: две первые формы — штатное «не
    сообщили», пустая строка — дефект стороны СОД, о котором пишем замечание.
    Для `preset_key` «неизвестного» значения не существует: это свободная
    строка `<стадия>:<тип>`, реестра пресетов в ГИП нет, поэтому непустое
    значение принимается как есть.

    Returns:
        Пару «значение либо None» и «замечание либо None».
    """
    if value is None:
        return None, None
    text = str(value).strip()
    if not text:
        return None, (
            f"{field_name}: пустая строка — трактуется как «не задано» (§3.1)"
        )
    if len(text) > max_len:
        raise PullValidationError(
            f"{field_name}: длиннее {max_len} символов"
        )
    return text, None


def _parse_stage(value: Any, field_name: str) -> str:
    """Стадия из конверта СОД → канонический код ГИП (`P` → `PD`).

    Контракт ред. 2.3, §1.3: перечень стадий у сторон единый — `PP`/`PD`/`RD`,
    стадия `ЭП` исключена полностью. Единственное расхождение обозначений —
    код ПД в модели СОД до пакета С15 (`Project.stage = "P"`); ГИП обязан
    принимать **оба** обозначения, отправлять — только `PD` (§1.3 п. 4).
    Нормализация делается здесь, на границе чтения: дальше по коду `P` не
    встречается (в БД не пишется, в payload не уходит).

    Алиасов, кроме `P`, нет. Неизвестное значение (в т.ч. `EP`) отклоняет
    **весь** конверт: `PullValidationError` → исход `rejected`, ноль записи
    (§3.4). Причина называется в тексте — `unknown_stage`.

    Args:
        value: Значение поля стадии из конверта.
        field_name: Имя поля контракта (попадает в диагностику).

    Returns:
        Канонический код стадии ГИП.

    Raises:
        PullValidationError: значение не из перечня `PP`/`PD`/`RD`.
    """
    text = _require_str(value, field_name)
    try:
        return normalize_incoming_stage(text, field_name=field_name).value
    except UnknownStageError as err:
        raise PullValidationError(str(err)) from err


def parse_k0_sections(
    body: dict[str, Any],
) -> tuple[K0SectionsSnapshot, list[str]]:
    """Разобрать конверт снимка К0-a (§3.1) — весь состав проекта.

    Снимок **полный**: отсутствие кода в `sections` означает архивацию, а не
    «не пришло» (§3.4). Поэтому любая ошибка разбора отклоняет снимок целиком
    (`PullValidationError`) — частичное применение исказило бы состав.

    Отдельный случай — `object_type`: поле объявлено обязательным, но его
    отсутствие, `null` или пустая строка **не** отклоняют снимок. Разделы
    применяются, а «тип объекта неизвестен» сохраняется как замечание
    (`diagnostics`), потому что от него зависит только доступность пресета,
    а не состав проекта.

    Так же необязателен `preset_key` (живой прогон 12.12.2026: СОД присылает
    `null` при незаданном типе объекта): отсутствие/`null`/`''` → `None`
    плюс замечание `K0_PRESET_KEY_UNKNOWN`, снимок не отклоняется. Поле
    информационное: на применение состава оно не влияет (§3.1).

    Признаки задания (ред. 2.5, §3.1/§3.2/§8 Г5) разбираются здесь же:
    `object_type_source` (`sod`/`gip`) и у строк `origin="assigned"` —
    `assigned_by_label`/`assigned_at`. Все три необязательны по значению:
    отсутствие/`null`/`''` даёт `None` (признак не сообщён), а неизвестное
    непустое значение `object_type_source` отклоняет снимок целиком — как у
    `object_type`, это уже чужая правда, а не «не задано».

    Args:
        body: Тело ответа СОД.

    Returns:
        Пару «разобранный снимок» и «замечания разбора» (для журнала).

    Raises:
        PullValidationError: Конверт или строка не соответствуют контракту.
    """
    object_type, object_warning = _optional_enum(
        ObjectType, body.get("object_type"), "object_type"
    )
    object_type_source, source_warning = _optional_enum(
        ObjectTypeSource,
        body.get("object_type_source"),
        "object_type_source",
    )
    preset_key, preset_warning = _optional_text(
        body.get("preset_key"), "preset_key"
    )
    diagnostics = [
        line
        for line in (object_warning, source_warning, preset_warning)
        if line is not None
    ]
    if object_type is None:
        diagnostics.append(K0_OBJECT_TYPE_UNKNOWN)
    if preset_key is None:
        diagnostics.append(K0_PRESET_KEY_UNKNOWN)
    snapshot = K0SectionsSnapshot(
        project_code=_require_str(body.get("project_code"), "project_code"),
        project_stage=_parse_stage(
            body.get("project_stage"), "project_stage"
        ),
        object_type=object_type,
        object_type_source=object_type_source,
        preset_key=preset_key,
        payload_version=_optional_str(
            body.get("payload_version"), max_len=MAX_ID_LEN
        ),
        generated_at=_parse_datetime(body.get("generated_at"), "generated_at"),
    )
    for index, raw in enumerate(_require_list(body, "sections")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"sections[{index}]: ожидался объект")
        prefix = f"sections[{index}]"
        snapshot.sections.append(
            K0Section(
                code=_require_str(
                    raw.get("code"), f"{prefix}.code", max_len=K0_CODE_MAX_LEN
                ),
                name=_require_str(
                    raw.get("name"), f"{prefix}.name", max_len=K0_NAME_MAX_LEN
                ),
                order=_parse_int(raw.get("order"), f"{prefix}.order") or 0,
                state=_require_enum(
                    SectionState, raw.get("state"), f"{prefix}.state"
                ),
                origin=(
                    _require_enum(
                        SectionOrigin, raw.get("origin"), f"{prefix}.origin"
                    )
                    if raw.get("origin") is not None
                    else None
                ),
                assigned_by_label=_optional_str(
                    raw.get("assigned_by_label"),
                    max_len=K0_ASSIGNED_LABEL_MAX_LEN,
                ),
                assigned_at=_parse_datetime(
                    raw.get("assigned_at"), f"{prefix}.assigned_at"
                ),
                full_code=_optional_str(
                    raw.get("full_code"), max_len=K0_FULL_CODE_MAX_LEN
                ),
                parent_code=_optional_str(
                    raw.get("parent_code"), max_len=K0_CODE_MAX_LEN
                ),
                canonical_mark=_optional_str(
                    raw.get("canonical_mark"), max_len=K0_MARK_MAX_LEN
                ),
                payload_version=_optional_str(
                    raw.get("payload_version"), max_len=MAX_ID_LEN
                ),
                updated_at=_parse_datetime(
                    raw.get("updated_at"), f"{prefix}.updated_at"
                ),
            )
        )
    codes = [section.code for section in snapshot.sections]
    duplicates = sorted({code for code in codes if codes.count(code) > 1})
    if duplicates:
        # Код — ключ стыковки (§3.2): два раздела с одним кодом в снимке
        # означают ошибку данных СОД, а не выбор ГИПа.
        raise PullValidationError(
            "sections: повторяющиеся коды " + ", ".join(duplicates)
        )
    return snapshot, diagnostics


def parse_k0_preset(body: dict[str, Any]) -> K0PresetSnapshot:
    """Разобрать конверт пресета-образца К0-b (§3.3).

    Args:
        body: Тело ответа СОД.

    Returns:
        Разобранный снимок пресета (без записи в БД: образец, не правда).

    Raises:
        PullValidationError: Конверт или строка не соответствуют контракту.
    """
    snapshot = K0PresetSnapshot(
        preset_key=_require_str(body.get("preset_key"), "preset_key"),
        stage=_parse_stage(body.get("stage"), "stage"),
        object_type=_require_enum(
            ObjectType, body.get("object_type"), "object_type"
        ),
        template=_require_str(body.get("template"), "template"),
        payload_version=_optional_str(
            body.get("payload_version"), max_len=MAX_ID_LEN
        ),
        generated_at=_parse_datetime(body.get("generated_at"), "generated_at"),
    )
    for index, raw in enumerate(_require_list(body, "sections")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"sections[{index}]: ожидался объект")
        prefix = f"sections[{index}]"
        snapshot.sections.append(
            K0PresetSection(
                code=_require_str(
                    raw.get("code"), f"{prefix}.code", max_len=K0_CODE_MAX_LEN
                ),
                name=_require_str(
                    raw.get("name"), f"{prefix}.name", max_len=K0_NAME_MAX_LEN
                ),
                order=_parse_int(raw.get("order"), f"{prefix}.order") or 0,
                parent_code=_optional_str(
                    raw.get("parent_code"), max_len=K0_CODE_MAX_LEN
                ),
                canonical_mark=_optional_str(
                    raw.get("canonical_mark"), max_len=K0_MARK_MAX_LEN
                ),
                note=_optional_str(raw.get("note"), max_len=K0_NOTE_MAX_LEN),
            )
        )
    codes = [section.code for section in snapshot.sections]
    duplicates = sorted({code for code in codes if codes.count(code) > 1})
    if duplicates:
        raise PullValidationError(
            "sections: повторяющиеся коды " + ", ".join(duplicates)
        )
    return snapshot

