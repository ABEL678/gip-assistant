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
- Признак `Premise.notified` («изменение доведено до исполнителя»): без него
  `changed_silently` — единственный исход изменения доказательства, а
  `requires_check` в живом потоке недостижим. См. `verdict_after_acknowledgement`.

Модуль чистый: работает только с доменными сущностями и перечислениями,
без БД, FastAPI, SQLAlchemy и Pydantic. Никаких LLM-вызовов — «агент»
здесь означает детерминированное правило (spec_week_1.md §6.1.4, уровень 1).
"""

from collections.abc import Iterable

from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.value_objects.enums import VerificationStatus
from backend.src.domain.value_objects.premise_data import PremiseDataField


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

    Доказательство — **любое** поле `data`, а не только поле с `owner`:
    правило 2 валидатора (`rule_based_goal_validator.py`, Rule 2) объявляет
    `no_data` при **любом** поле `data` без владельца, а правила 4–5 берут
    срок из поля `deadline`. Значит появление/исчезновение/правка любого
    поля меняет основание вердикта, и вердикт обязан пересмотреться:
    переинвалидация здесь безопаснее залипания `confirmed` (аудит ветки
    `feat/validator-agent`, M-1).

    `goal` сохранён в подписи как контекст правила; набор полей от него
    не зависит (см. `evidence_fields`).
    """
    return evidence_fields(premise.data)


def evidence_fields(data: dict[str, object]) -> set[str]:
    """То же по снимку `Premise.data` (нужно для снимка «до» изменения).

    Правка может **снять владельца** у поля или **добавить** поле без
    владельца: в одном снимке поле уже не доказательство, в другом — ещё
    не доказательство, а вердикт всё равно обязан пересмотреться. Поэтому
    вызывающая сторона объединяет снимки «до» и «после».
    """
    return set(data)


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
        остановиться и выяснить (DOMAIN.md §4.4.1). Сигнал **устойчив**:
        повторное изменение доказательства его не понижает — иначе ГИП
        потерял бы признак, что смежник менял данные молча (аудит ветки
        `feat/validator-agent`, M-2). Снимает сигнал не это правило и не
        очередная правка вводной, а ознакомление с изменением
        (`verdict_after_acknowledgement`) либо перепроверка вердикта
        (`POST /goals/{id}/validate`).
        `REQUIRES_CHECK` — вердикт и без того не «подтверждено»; изменение
        данных не делает его «не соответствует» (правило «нет данных ≠
        не соответствует»), но требует перепроверки.

    Решение владельца (дата — по журналу проекта, `docs/context/TASKS.md`):
    «при изменении данных статус проверки
    переводится в "требует проверки"». Для цели в «не подтверждена»
    (`NOT_CONFIRMED`) это означает **именно** `REQUIRES_CHECK`, а не
    сохранение прежнего вердикта: основание записанного противоречия
    изменилось, поэтому вывод «не соответствует» больше не опирается на
    актуальные данные — его нужно подтвердить заново. Этим закрыт открытый
    вопрос **m-1** аудита `docs/audit/2026-12-15-gip-validator-agent.md`
    («`not_confirmed` молча повышается до `requires_check`»): поведение
    признано верным и зафиксировано явной веткой, текстом правила
    (DOMAIN.md §4.4.1, API.md §1.2) и тестом.

    Note:
        Правило описывает изменение **до** ознакомления: правка `data` всегда
        ставит `Premise.notified` в False (`PremiseService.update`), поэтому
        здесь нет ветки для «известного» изменения — она нужна не тут, а в
        `verdict_after_acknowledgement`.
    """
    if not set(changed_fields) & set(evidence_fields):
        return None
    if current is VerificationStatus.CONFIRMED:
        return VerificationStatus.CHANGED_SILENTLY
    if current is VerificationStatus.CHANGED_SILENTLY:
        return VerificationStatus.CHANGED_SILENTLY
    # Решение владельца (дата — по журналу проекта, `docs/context/TASKS.md`):
    # «при изменении данных статус проверки переводится в "требует проверки"» —
    # в том числе из «не подтверждена». Ветка **семантически совпадает** с общим
    # `return` ниже: она не добавляет поведения, а делает решение видимым в коде.
    # Поведение зафиксировано тестами и текстами правил, поэтому удаление ветки
    # тестов не роняет — это читаемость, а не новое поведение.
    if current is VerificationStatus.NOT_CONFIRMED:
        return VerificationStatus.REQUIRES_CHECK
    # `NO_DATA`, `REQUIRES_CHECK` и любой будущий статус: перепроверка.
    return VerificationStatus.REQUIRES_CHECK


def verdict_after_acknowledgement(
    current: VerificationStatus,
) -> VerificationStatus | None:
    """Вердикт после ознакомления исполнителя с изменением доказательства.

    Ознакомление (`Premise.notified` → True) снимает сигнал «изменено молча»:
    изменение больше не молчаливое, но и не проверенное — цель переходит в
    `REQUIRES_CHECK` («требует проверки»). Это и делает `REQUIRES_CHECK`
    достижимым в живом потоке для ранее подтверждённой цели: до ознакомления
    такая цель уходит в `changed_silently` и остаётся там (M-2).

    Returns:
        `REQUIRES_CHECK` — если действующий вердикт `CHANGED_SILENTLY`.
        `None` — во всех прочих случаях (ознакомление вердикт не меняет).
    """
    if current is VerificationStatus.CHANGED_SILENTLY:
        return VerificationStatus.REQUIRES_CHECK
    return None



def _as_field(raw: object) -> PremiseDataField | None:
    """Привести сырое значение `data` к `PremiseDataField`."""
    if raw is None:
        return None
    if isinstance(raw, PremiseDataField):
        return raw
    if isinstance(raw, dict):
        return PremiseDataField(**raw)
    return PremiseDataField(value=raw)
