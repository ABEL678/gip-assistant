"""Правило устаревания вердикта при изменении доказательства (DOMAIN.md §4.4.1).

Отвечает на вопрос, которого не задаёт `RuleBasedGoalValidator`:
валидатор считает, достаточно ли данных **сейчас**, а это правило решает,
что делать с **ранее выданным** вердиктом, когда доказательство изменилось.

Документальная основа — `docs/context/DOMAIN.md` §4.4.1:

- «**изменено молча** (`changed_silently`) — есть изменение, но смежник
  не уведомил. Это не "нет данных" и не "не соответствует". Это сигнал
  к остановке и выяснению».
- Правило «**изменено молча** ≠ **принято**».
- Правило «**нет данных** ≠ **не соответствует**»: отсутствие/изменение
  данных нельзя молча превращать в `not_confirmed`.

Модуль чистый: работает только с доменными сущностями и перечислениями,
без БД, FastAPI, SQLAlchemy и Pydantic. Никаких LLM-вызовов — «агент»
здесь означает детерминированное правило (spec_week_1.md §6.1.4, уровень 1).
"""

from collections.abc import Iterable

from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.value_objects.enums import VerificationStatus
from backend.src.domain.value_objects.premise_data import PremiseDataField

# Поле вводной, из которого строки 4/5 валидатора берут срок цели.
DEADLINE_FIELD = "deadline"


def changed_data_fields(
    old_data: dict[str, object],
    new_data: dict[str, object],
) -> set[str]:
    """Поля `Premise.data`, которые изменились (значение или владелец).

    Смена `owner` — тоже изменение доказательства: без владельца поле
    перестаёт быть доказательством (правило 2 валидатора).
    """
    changed: set[str] = set()
    for name in set(old_data) | set(new_data):
        old_field = _as_field(old_data.get(name))
        new_field = _as_field(new_data.get(name))
        if old_field is None or new_field is None:
            if old_field is not new_field:
                changed.add(name)
            continue
        if (old_field.value, old_field.owner) != (new_field.value, new_field.owner):
            changed.add(name)
    return changed


def evidence_fields_for_goal(goal: Goal, premise: Premise) -> set[str]:
    """Поля вводной, на которых держится вердикт цели.

    Доказательство — поле `data` с указанным `owner` (spec_week_1.md §6.1.1,
    правила 2–3). Дополнительно: если у цели задан `deadline`, то поле
    `deadline` вводной — источник срока (правила 4–5), даже если владелец
    у него не проставлен: его изменение меняет основание вердикта.
    """
    return evidence_fields(goal, premise.data)


def evidence_fields(goal: Goal, data: dict[str, object]) -> set[str]:
    """То же по снимку `Premise.data` (нужно для снимка «до» изменения).

    Правка может **снять** владельца у поля: тогда в новом снимке поле уже
    не доказательство, а вердикт всё равно обязан пересмотреться. Поэтому
    вызывающая сторона объединяет снимки «до» и «после».
    """
    fields: set[str] = set()
    for name in data:
        field = _as_field(data.get(name))
        if field is not None and field.owner is not None:
            fields.add(name)
    if goal.deadline is not None and DEADLINE_FIELD in data:
        fields.add(DEADLINE_FIELD)
    return fields


def verdict_after_evidence_change(
    current: VerificationStatus,
    changed_fields: Iterable[str],
    evidence_fields: Iterable[str],
) -> VerificationStatus | None:
    """Вердикт после изменения доказательства. Три исхода.

    Args:
        current: действующий вердикт цели.
        changed_fields: изменённые поля вводной.
        evidence_fields: поля, на которых держится вердикт.

    Returns:
        `None` — доказательство не затронуто, вердикт остаётся прежним.
        `CHANGED_SILENTLY` — было доказано, а доказательство изменили:
        остановиться и выяснить (DOMAIN.md §4.4.1).
        `REQUIRES_CHECK` — вердикт и без того не «подтверждено»; изменение
        данных не делает его «не соответствует» (правило «нет данных ≠
        не соответствует»), но требует перепроверки.
    """
    if not set(changed_fields) & set(evidence_fields):
        return None
    if current is VerificationStatus.CONFIRMED:
        return VerificationStatus.CHANGED_SILENTLY
    return VerificationStatus.REQUIRES_CHECK


def _as_field(raw: object) -> PremiseDataField | None:
    """Привести сырое значение `data` к `PremiseDataField`."""
    if raw is None:
        return None
    if isinstance(raw, PremiseDataField):
        return raw
    if isinstance(raw, dict):
        return PremiseDataField(**raw)
    return PremiseDataField(value=raw)
