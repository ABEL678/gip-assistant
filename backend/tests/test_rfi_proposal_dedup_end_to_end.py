"""Сквозной тест дедупликации RFI-предложений на реальной БД.

Сценарий (spec_week_4 §11, долг 6.12d):
предложение create → утверждение (создан RFI по той же причине)
→ повторный GET /proposals возвращает пустой список.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.decision import DecisionModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.goal_repository import (
    SqlAlchemyGoalRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.rfi_repository import (
    SqlAlchemyRfiRepository,
)
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.services.rfi_proposal_service import (
    DECISION_AGE_DAYS,
    RfiProposalService,
)
from backend.src.domain.services.rfi_service import RfiService


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


@pytest.mark.asyncio(loop_scope="function")
async def test_proposal_suppressed_after_approval(session):
    """Утверждённое предложение не возвращается вторым вызовом propose_rfis."""
    project_id = uuid4()
    session.add(
        Project(
            id=project_id,
            name="RFI dedup project",
            code=f"RFI-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    await session.flush()
    decision_id = uuid4()
    created = date.today() - timedelta(days=DECISION_AGE_DAYS + 1)
    session.add(
        DecisionModel(
            id=decision_id,
            project_id=project_id,
            formulation="Передать расчёт ВК на субподряд",
            state="plan",
            created_at=datetime(
                created.year, created.month, created.day, tzinfo=UTC
            ),
        )
    )
    await session.flush()

    decision_repo = SqlAlchemyDecisionRepository(session)
    rfi_repo = SqlAlchemyRfiRepository(session)
    proposal_service = RfiProposalService(
        decision_repo=decision_repo, rfi_repo=rfi_repo
    )

    first = await proposal_service.propose_rfis(project_id)
    assert len(first) == 1
    assert first[0].action == "create"
    assert first[0].reason_decision_id == decision_id

    # Утверждение предложения — создание RFI по той же причине
    rfi_service = RfiService(
        task_repo=SqlAlchemyTaskRepository(session),
        project_repo=SqlAlchemyProjectRepository(session),
        decision_repo=decision_repo,
        goal_repo=SqlAlchemyGoalRepository(session),
        rfi_repo=rfi_repo,
    )
    created_rfi = await rfi_service.create(
        project_id=project_id,
        title=first[0].formulation,
        rfi_cause_decision_id=decision_id,
        rfi_due_date=first[0].rfi_due_date,
    )
    assert created_rfi.is_rfi is True

    second = await proposal_service.propose_rfis(project_id)
    assert second == []
