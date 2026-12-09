"""Тест расширения Decision.decision_type (5.2, тест 30)."""

from __future__ import annotations

import pytest

from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.domain.entities.decision import Decision
from backend.src.domain.value_objects.enums import DecisionType


@pytest.mark.asyncio(loop_scope="function")
async def test_decision_type_default_and_persist(spine_session):
    from backend.tests.spine_test_utils import seed_project

    project = await seed_project(spine_session)
    repo = SqlAlchemyDecisionRepository(spine_session)

    created = await repo.save(
        Decision(project_id=project.id, formulation="Решение по умолчанию")
    )
    assert created.decision_type == DecisionType.DECISION

    fetched = await repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.decision_type == DecisionType.DECISION

    created.decision_type = DecisionType.PRESENTATION
    updated = await repo.save(created)
    fetched = await repo.get_by_id(created.id)
    assert updated.decision_type == DecisionType.PRESENTATION
    assert fetched.decision_type == DecisionType.PRESENTATION

    # Существующие состояния не переименованы (значение enum не изменилось).
    assert {m.value for m in DecisionType} == {
        "decision",
        "presentation",
        "retrospective",
    }
