"""Тесты правила устаревания вердикта при изменении доказательства.

DOMAIN.md §4.4.1: «изменено молча ≠ принято», «нет данных ≠ не соответствует».
"""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.services.premise_service import PremiseService
from backend.src.domain.services.verdict_staleness import (
    changed_data_fields,
    evidence_fields_for_goal,
    verdict_after_evidence_change,
)
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    VerificationStatus,
)
from backend.src.domain.value_objects.premise_data import PremiseDataField

CONFIRMED = VerificationStatus.CONFIRMED
CHANGED_SILENTLY = VerificationStatus.CHANGED_SILENTLY
REQUIRES_CHECK = VerificationStatus.REQUIRES_CHECK
NO_DATA = VerificationStatus.NO_DATA
NOT_CONFIRMED = VerificationStatus.NOT_CONFIRMED


# ---------- Чистое правило: три исхода ----------


def test_untouched_evidence_keeps_verdict():
    """Исход 1: изменённое поле не доказательство — вердикт остаётся."""
    assert (
        verdict_after_evidence_change(CONFIRMED, {"note"}, {"deadline"})
        is None
    )
    assert (
        verdict_after_evidence_change(CONFIRMED, set(), {"deadline"}) is None
    )


def test_confirmed_evidence_changed_becomes_changed_silently():
    """Исход 2: было доказано, доказательство изменили — «изменено молча»."""
    assert (
        verdict_after_evidence_change(CONFIRMED, {"deadline"}, {"deadline"})
        is CHANGED_SILENTLY
    )


@pytest.mark.parametrize(
    "current",
    [NO_DATA, REQUIRES_CHECK, NOT_CONFIRMED],
)
def test_not_confirmed_evidence_changed_becomes_requires_check(current):
    """Исход 3: вердикт не «подтверждено» — перепроверить, не «не соответствует».

    DOMAIN.md §4.4.1: «нет данных» ≠ «не соответствует» — изменение
    доказательства не должно молча превращать статус в `not_confirmed`.
    """
    assert (
        verdict_after_evidence_change(current, {"deadline"}, {"deadline"})
        is REQUIRES_CHECK
    )


def test_not_confirmed_evidence_change_requires_check_by_owner_decision():
    """Решение владельца (дата — по журналу проекта, `docs/context/TASKS.md`):
    изменение данных → «требует проверки».

    Цитата решения: «при изменении данных статус проверки переводится в
    "требует проверки"». Аудит `docs/audit/2026-12-15-gip-validator-agent.md`
    (m-1) вынес вопрос владельцу: оставлять ли `not_confirmed` при изменении
    доказательства или переводить в `requires_check`. Ответ — **переводить**:
    основание записанного противоречия изменилось, вывод «не соответствует»
    больше не опирается на актуальные данные, поэтому вердикт возвращается
    в проверку, а не сохраняется молча.
    """
    assert (
        verdict_after_evidence_change(NOT_CONFIRMED, {"deadline"}, {"deadline"})
        is REQUIRES_CHECK
    )


def test_owner_decision_keeps_other_statuses_as_before():
    """Правка не меняет поведение прочих статусов (регрессия решения владельца).

    `confirmed` по-прежнему даёт «изменено молча» (`changed_silently`),
    «изменено молча» устойчиво, `no_data`/`requires_check` — перепроверка,
    а незатронутое доказательство вердикт не меняет вовсе.
    """
    assert (
        verdict_after_evidence_change(CONFIRMED, {"deadline"}, {"deadline"})
        is CHANGED_SILENTLY
    )
    assert (
        verdict_after_evidence_change(
            CHANGED_SILENTLY, {"deadline"}, {"deadline"}
        )
        is CHANGED_SILENTLY
    )
    assert (
        verdict_after_evidence_change(NO_DATA, {"deadline"}, {"deadline"})
        is REQUIRES_CHECK
    )
    assert (
        verdict_after_evidence_change(REQUIRES_CHECK, {"deadline"}, {"deadline"})
        is REQUIRES_CHECK
    )
    # Доказательство не затронуто — вердикт остаётся, в том числе «не подтверждена».
    assert (
        verdict_after_evidence_change(NOT_CONFIRMED, {"note"}, {"deadline"})
        is None
    )


def test_changed_silently_survives_further_change():
    """Сигнал «изменено молча» устойчив: второе изменение его не понижает.

    M-2 аудита `feat/validator-agent`: раньше повторное изменение доказательства
    уводило `CHANGED_SILENTLY` в `REQUIRES_CHECK`, и ГИП терял признак, что
    смежник менял данные молча (DOMAIN.md §4.4.1 — «сигнал к остановке и
    выяснению»). Снимает сигнал перепроверка вердикта, а не очередная правка.
    """
    assert (
        verdict_after_evidence_change(
            CHANGED_SILENTLY, {"deadline"}, {"deadline"}
        )
        is CHANGED_SILENTLY
    )


# ---------- Вспомогательные правила ----------


def test_changed_data_fields_sees_value_and_owner_change():
    """Смена значения и смена владельца — оба изменение доказательства."""
    old = {"deadline": PremiseDataField(value="2026-12-01", owner="contract")}
    new_value = {"deadline": PremiseDataField(value="2027-01-15", owner="contract")}
    new_owner = {"deadline": PremiseDataField(value="2026-12-01", owner=None)}
    assert changed_data_fields(old, new_value) == {"deadline"}
    assert changed_data_fields(old, new_owner) == {"deadline"}


def test_changed_data_fields_ignores_identical_and_detects_added():
    """Одинаковые данные — не изменение; появившееся поле — изменение."""
    same = {"deadline": PremiseDataField(value="2026-12-01", owner="contract")}
    assert changed_data_fields(same, dict(same)) == set()
    assert changed_data_fields({}, same) == {"deadline"}
    assert changed_data_fields(same, {}) == {"deadline"}


def test_evidence_fields_are_all_premise_data_fields():
    """Доказательство — любое поле `data`, не только поле с владельцем.

    Правило 2 валидатора даёт `no_data` при **любом** поле без `owner`
    (`rule_based_goal_validator.py`, Rule 2), поэтому owner-less поле тоже
    основание вердикта (M-1 аудита `feat/validator-agent`).
    """
    premise = _premise(
        data={
            "deadline": PremiseDataField(value="2026-12-01", owner="contract"),
            "scope": PremiseDataField(value="том 7", owner="tz"),
            "note": "без владельца",
        }
    )
    expected = {"deadline", "scope", "note"}
    assert evidence_fields_for_goal(_goal(deadline=date(2026, 12, 1)), premise) == expected
    assert evidence_fields_for_goal(_goal(deadline=None), premise) == expected


def test_ownerless_field_is_evidence_for_any_goal():
    """Поле без владельца — основание вердикта независимо от `deadline` цели."""
    premise = _premise(
        data={"deadline": PremiseDataField(value="2026-12-01", owner=None)}
    )
    assert evidence_fields_for_goal(_goal(deadline=None), premise) == {"deadline"}
    assert evidence_fields_for_goal(
        _goal(deadline=date(2026, 12, 1)), premise
    ) == {"deadline"}
    # Пустая вводная доказательств не несёт (правило 1: нет данных).
    assert evidence_fields_for_goal(_goal(deadline=None), _premise(data={})) == set()


# ---------- Точка применения: изменение данных меняет вердикт ----------


@pytest.fixture
def premise() -> Premise:
    return _premise(
        data={"deadline": PremiseDataField(value="2026-12-01", owner="contract")}
    )


@pytest.fixture
def premise_repo(premise: Premise) -> AsyncMock:
    repo = AsyncMock()
    repo.get_by_id.return_value = premise
    repo.save.side_effect = lambda p: p
    return repo


@pytest.fixture
def goal(premise: Premise) -> Goal:
    goal = _goal(deadline=date(2026, 12, 1), project_id=premise.project_id)
    goal.premise_ids = [premise.id]
    goal.verification_status = CONFIRMED
    return goal


@pytest.fixture
def goal_repo(goal: Goal) -> AsyncMock:
    repo = AsyncMock()
    repo.list_by_project.return_value = [goal]
    repo.save.side_effect = lambda g: g
    return repo


async def test_update_changes_verdict_of_dependent_goal(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Правка доказательства в вводной переводит «подтверждено» в стоп-сигнал."""
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-01-15", owner="contract")},
    )

    assert goal.verification_status is CHANGED_SILENTLY
    goal_repo.save.assert_awaited_once_with(goal)


async def test_update_without_changes_keeps_verdict(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Правка без фактического изменения данных вердикт не трогает."""
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2026-12-01", owner="contract")},
    )

    assert goal.verification_status is CONFIRMED
    goal_repo.save.assert_not_awaited()


async def test_adding_ownerless_field_invalidates_confirmed(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """M-1: добавление поля **без владельца** тоже снимает «подтверждено».

    Валидатор правилом 2 объявляет `no_data` при любом поле `data` без
    `owner`, поэтому появление такого поля меняет основание вердикта:
    `confirmed` не имеет права залипнуть (воспроизведение аудитора:
    `changed={'note'}` → `verdict_after_evidence_change` возвращал `None`).
    """
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={
            "deadline": PremiseDataField(
                value="2026-12-01", owner="contract"
            ),
            "note": PremiseDataField(value="уточнение", owner=None),
        },
    )

    assert goal.verification_status is CHANGED_SILENTLY
    goal_repo.save.assert_awaited_once_with(goal)


async def test_removing_ownerless_field_invalidates_confirmed(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """M-1: удаление поля без владельца — тоже изменение основания вердикта.

    Поле без `owner` давало `no_data`; его удаление меняет то, что увидит
    валидатор, поэтому вердикт пересматривается (снимок «до» обязателен).
    """
    premise.data["note"] = PremiseDataField(value="уточнение", owner=None)
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2026-12-01", owner="contract")},
    )

    assert goal.verification_status is CHANGED_SILENTLY


async def test_not_confirmed_goal_becomes_requires_check_on_evidence_change(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Точка применения: «не подтверждена» + правка данных → «требует проверки».

    Решение владельца (дата — по журналу проекта, `docs/context/TASKS.md`;
    «при изменении данных статус проверки
    переводится в "требует проверки"») на живом пути: `PATCH` вводной
    переписывает `goals.verification_status` из `not_confirmed` в
    `requires_check`, а не оставляет записанное противоречие молча.
    """
    goal.verification_status = NOT_CONFIRMED
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-01-15", owner="contract")},
    )

    assert goal.verification_status is REQUIRES_CHECK
    goal_repo.save.assert_awaited_once_with(goal)


async def test_not_confirmed_goal_keeps_verdict_when_evidence_untouched(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Поведение не меняется: правка вне доказательства не трогает «не подтверждена».

    `data` в правке **не передаётся вовсе**, поэтому тест не зависит от значения
    поля в фикстуре: смена значения в фикстуре его не развернёт.
    """
    goal.verification_status = NOT_CONFIRMED
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        name="Договор на разработку (ред. 2)",
    )

    assert goal.verification_status is NOT_CONFIRMED
    goal_repo.save.assert_not_awaited()


async def test_repeated_evidence_change_keeps_changed_silently(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """M-2: второе изменение доказательства не стирает сигнал «изменено молча»."""
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-01-15", owner="contract")},
    )
    assert goal.verification_status is CHANGED_SILENTLY

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-02-20", owner="contract")},
    )
    assert goal.verification_status is CHANGED_SILENTLY


async def test_removing_owner_counts_as_evidence_change(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Снятие владельца у поля-доказательства тоже меняет вердикт.

    Проверяется снимок «до»: без него поле просто выпало бы из доказательств
    и «подтверждено» осталось бы молча.
    """
    goal.deadline = None
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2026-12-01", owner=None)},
    )

    assert goal.verification_status is CHANGED_SILENTLY


async def test_update_ignores_goal_without_this_premise(
    premise: Premise,
    premise_repo: AsyncMock,
    goal_repo: AsyncMock,
):
    """Цель, не ссылающаяся на вводную, не пересматривается."""
    other = _goal(deadline=date(2026, 12, 1), project_id=premise.project_id)
    other.premise_ids = [uuid4()]
    other.verification_status = CONFIRMED
    goal_repo.list_by_project.return_value = [other]

    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)
    await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-01-15", owner="contract")},
    )

    assert other.verification_status is CONFIRMED
    goal_repo.save.assert_not_awaited()


async def test_delete_invalidates_dependent_goal(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Удаление вводной уносит доказательство — вердикт пересматривается."""
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.delete(premise.id)

    assert goal.verification_status is CHANGED_SILENTLY
    premise_repo.delete.assert_awaited_once_with(premise.id)


async def test_service_without_goal_repo_keeps_old_behaviour(
    premise: Premise,
    premise_repo: AsyncMock,
):
    """Без `goal_repo` сервис работает как раньше: только вводные."""
    service = PremiseService(repo=premise_repo)

    saved = await service.update(
        premise.id,
        data={"deadline": PremiseDataField(value="2027-01-15", owner="contract")},
    )

    assert saved is premise


# ---------- Фабрики ----------


def _premise(**overrides) -> Premise:
    params = {
        "project_id": uuid4(),
        "category": PremiseCategory.CONTRACT,
        "name": "Договор",
    }
    params.update(overrides)
    return Premise(**params)


def _goal(**overrides) -> Goal:
    params = {"project_id": uuid4(), "formulation": "Сдать том 7"}
    params.update(overrides)
    return Goal(**params)
