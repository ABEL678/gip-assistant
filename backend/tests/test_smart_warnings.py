"""Тесты SMART-предупреждений (шаг 1.3, решение владельца Д4).

Ключевое свойство: предупреждения **не меняют вердикт** проверки, не попадают
ни в `missing`, ни в `contradictions` и не ломают существующие правила.
"""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.application.dto.validation_result import ValidationResult
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.entities.project_standard import ProjectStandard
from backend.src.domain.entities.result import Result
from backend.src.domain.services.backlog_item_service import smart_warnings
from backend.src.domain.services.rule_based_goal_validator import (
    RuleBasedGoalValidator,
    smart_goal_warnings,
)
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    ProjectStandardType,
    VerificationStatus,
)


def _premise(category: PremiseCategory, data: dict, name: str) -> Premise:
    return Premise(
        id=uuid4(),
        project_id=uuid4(),
        category=category,
        name=name,
        data=data,
    )


def _goal(**kwargs) -> Goal:
    base = {
        "project_id": uuid4(),
        "formulation": "Сдать проект в срок",
        "deadline": date(2026, 12, 1),
        "priority": 2,
    }
    base.update(kwargs)
    return Goal(**base)


def _validator(goal: Goal) -> RuleBasedGoalValidator:
    premise = _premise(
        PremiseCategory.CONTRACT,
        {"deadline": {"value": "2026-12-01", "owner": "contract", "source": None}},
        "Договор",
    )
    second = _premise(
        PremiseCategory.TZ,
        {"requirement": {"value": "Сдать том 7", "owner": "tz", "source": None}},
        "ТЗ",
    )
    goal.premise_ids = [premise.id, second.id]

    goal_repo = AsyncMock()
    goal_repo.get_by_id = AsyncMock(return_value=goal)
    premise_repo = AsyncMock()
    premise_repo.get_by_id = AsyncMock(side_effect={premise.id: premise, second.id: second}.get)
    premise_repo.list_by_source_goal = AsyncMock(return_value=[])
    result_repo = AsyncMock()
    result_repo.list_by_goal = AsyncMock(
        return_value=[Result(project_id=goal.project_id, formulation="Том 7 сдан")]
    )
    standard_repo = AsyncMock()
    standard_repo.list_by_goal = AsyncMock(
        return_value=[
            ProjectStandard(
                premise_id=premise.id,
                type=ProjectStandardType.DEADLINE,
                value={"deadline": "2026-12-01"},
            )
        ]
    )
    return RuleBasedGoalValidator(
        goal_repo=goal_repo,
        premise_repo=premise_repo,
        result_repo=result_repo,
        standard_repo=standard_repo,
    )


def test_validation_result_warnings_default_empty():
    """`warnings` аддитивно и по умолчанию пуст — прежние вызовы не ломаются."""
    result = ValidationResult(
        goal_id=uuid4(),
        verification_status=VerificationStatus.CONFIRMED,
    )
    assert result.warnings == []


def test_smart_goal_warnings_rules():
    """Нет срока / нет приоритета / нет числа в формулировке — три подсказки."""
    bare = Goal(project_id=uuid4(), formulation="Сдать проект")
    warnings = smart_goal_warnings(bare)
    assert len(warnings) == 3
    assert any("срок" in w for w in warnings)
    assert any("приоритет" in w for w in warnings)
    assert any("измеримого результата" in w for w in warnings)

    full = _goal(formulation="Сдать том 7 до 99% готовности", priority=1)
    assert smart_goal_warnings(full) == []


@pytest.mark.asyncio
async def test_validator_verdict_unchanged_by_warnings():
    """Вердикт CONFIRMED тот же с предупреждениями и без них."""
    confirming = _goal(formulation="Сдать том 7 в срок", priority=2)
    result_with_priority = await _validator(confirming).validate(confirming.id)
    assert result_with_priority.verification_status == VerificationStatus.CONFIRMED
    assert result_with_priority.warnings == []

    no_priority = _goal(formulation="Сдать том 7 в срок", priority=None)
    result_without_priority = await _validator(no_priority).validate(no_priority.id)
    assert result_without_priority.verification_status == VerificationStatus.CONFIRMED
    assert any("приоритет" in w for w in result_without_priority.warnings)

    # Предупреждение не утекло в missing/contradictions.
    assert not any(
        "SMART" in item
        for item in result_without_priority.missing + result_without_priority.contradictions
    )


@pytest.mark.asyncio
async def test_validator_warns_about_missing_measurable_result():
    """Формулировка без чисел — предупреждение, вердикт не меняется."""
    goal = _goal(formulation="Сдать проект в срок", priority=1)
    result = await _validator(goal).validate(goal.id)
    assert any("измеримого результата" in w for w in result.warnings)
    assert result.verification_status == VerificationStatus.CONFIRMED


def test_backlog_smart_warnings_only_warn():
    """Элемент состава: нет числа в формулировке — предупреждение (не ошибка)."""
    warnings = smart_warnings("Разработать раздел АР: планы и разрезы")
    assert [w.severity for w in warnings] == ["warning"]
    assert "измеримого результата" in warnings[0].message

    assert smart_warnings("Разработать раздел АР: 2 комплекта, 160 н/ч") == []
