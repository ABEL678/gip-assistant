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


def test_changed_silently_is_idempotent():
    """Повторное изменение не «повышает» и не «понижает» статус."""
    assert (
        verdict_after_evidence_change(
            CHANGED_SILENTLY, {"deadline"}, {"deadline"}
        )
        is REQUIRES_CHECK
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


def test_evidence_fields_are_fields_with_owner_plus_deadline():
    """Доказательство — поле с владельцем; срок цели опирается на `deadline`."""
    premise = _premise(
        data={
            "deadline": PremiseDataField(value="2026-12-01", owner="contract"),
            "scope": PremiseDataField(value="том 7", owner="tz"),
            "note": "без владельца",
        }
    )
    goal = _goal(deadline=date(2026, 12, 1))
    assert evidence_fields_for_goal(goal, premise) == {"deadline", "scope"}

    # Срок цели не задан — поле `deadline` остаётся доказательством
    # по владельцу, а не по связи со сроком.
    goal_without_deadline = _goal(deadline=None)
    assert evidence_fields_for_goal(goal_without_deadline, premise) == {
        "deadline",
        "scope",
    }


def test_deadline_without_owner_is_evidence_only_for_goal_with_deadline():
    """Поле `deadline` без владельца — источник срока, если у цели есть срок."""
    premise = _premise(
        data={"deadline": PremiseDataField(value="2026-12-01", owner=None)}
    )
    assert evidence_fields_for_goal(_goal(deadline=None), premise) == set()
    assert evidence_fields_for_goal(
        _goal(deadline=date(2026, 12, 1)), premise
    ) == {"deadline"}


def test_evidence_fields_without_owner_are_not_deadline_evidence():
    """Без `deadline` у цели поле вводной — не доказательство без владельца."""
    premise = _premise(
        data={"deadline": PremiseDataField(value="2026-12-01", owner=None)}
    )
    assert evidence_fields_for_goal(_goal(deadline=None), premise) == set()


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


async def test_update_of_unrelated_field_keeps_verdict(
    premise: Premise,
    premise_repo: AsyncMock,
    goal: Goal,
    goal_repo: AsyncMock,
):
    """Правка поля, не входящего в доказательства, вердикт не трогает."""
    service = PremiseService(repo=premise_repo, goal_repo=goal_repo)

    await service.update(
        premise.id,
        data={
            "deadline": PremiseDataField(
                value="2026-12-01", owner="contract"
            ),
            "note": PremiseDataField(value="комментарий", owner=None),
        },
    )

    assert goal.verification_status is CONFIRMED
    goal_repo.save.assert_not_awaited()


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
