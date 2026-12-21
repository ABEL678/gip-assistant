"""Unit-тесты G-B06 на доменных сервисах предложений (без БД).

Проверяется: отклонение сохраняется в журнале (кто/когда/причина),
отклонённое предложение возвращается с пометкой rejected и следом,
повтор идемпотентен, неизвестное предложение → ProposalNotFoundError,
отклонённое нельзя утвердить (ProposalConflictError), утверждение из
предложения пишет след approve_from_proposal.
"""

from datetime import date, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.adapters.api.routes import rfis as _rfis_module  # noqa: F401
from backend.src.application.dto.rfi import RfiProposal
from backend.src.domain.entities.decision_journal import (
    ACTION_APPROVE_FROM_PROPOSAL,
    ACTION_REJECT_PROPOSAL,
    ENTITY_DECISION,
    ENTITY_DECISION_PROPOSAL,
    ENTITY_GOAL,
    ENTITY_GOAL_PROPOSAL,
    ENTITY_RFI,
    ENTITY_RFI_PROPOSAL,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.decision_proposal_service import (
    DecisionProposalService,
)
from backend.src.domain.services.decision_service import DecisionService
from backend.src.domain.services.goal_proposal_service import (
    GoalProposalService,
)
from backend.src.domain.services.goal_service import GoalService
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.rfi_proposal_service import RfiProposalService
from backend.src.domain.value_objects.enums import (
    GoalState,
    PremiseCategory,
    RfiState,
    UserRole,
)
from backend.tests.test_rfi_agent_service import FakeJournalRepository

TODAY = date.today()


def gip() -> User:
    return User(id=uuid4(), name="ГИП", role=UserRole.GIP)


class _ListRepo:
    """Минимальный репозиторий: list_by_project."""

    def __init__(self, rows):
        self.rows = rows

    async def list_by_project(self, project_id):
        return [r for r in self.rows if r.project_id == project_id]


class _RfiRepo:
    def __init__(self, rows: list[Task]):
        self.rows = rows

    async def list_by_project(self, project_id):
        return [r for r in self.rows if r.project_id == project_id]

    async def list_rfis_by_project(self, project_id):
        return [r for r in self.rows if r.project_id == project_id]

    async def list_overdue(self, today, project_id):
        return [
            r
            for r in self.rows
            if r.project_id == project_id
            and r.rfi_due_date is not None
            and r.rfi_due_date < today
            and r.rfi_state not in (RfiState.CLOSED, RfiState.REGISTERED)
        ]


# ---------- Цели ----------


def _goal_project():
    project_id = uuid4()
    premise = Premise(
        id=uuid4(),
        project_id=project_id,
        category=PremiseCategory.CONTRACT,
        name="Договор",
        data={"deadline": (TODAY + timedelta(days=30)).isoformat()},
    )
    journal = FakeJournalRepository()
    service = GoalProposalService(_ListRepo([premise]), journal_repo=journal)
    return project_id, service, journal


@pytest.mark.asyncio
async def test_goal_proposal_active_by_default_then_rejected_with_trace():
    project_id, service, journal = _goal_project()
    actor = gip()

    proposals = await service.propose_goals(project_id)
    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal.status == "active"
    assert proposal.rejected_by is None
    assert proposal.rejected_at is None
    assert proposal.rejection_reason is None

    entry = await service.reject_proposal(
        project_id,
        proposal.id,
        actor_user_id=actor.id,
        actor_role=actor.role.value,
        reason="  не актуально  ",
    )

    assert entry.action == ACTION_REJECT_PROPOSAL
    assert entry.entity_type == ENTITY_GOAL_PROPOSAL
    assert entry.entity_id == proposal.id
    assert entry.proposal_id == proposal.id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == actor.role.value
    assert entry.reason == "не актуально"
    assert entry.created_at is not None
    assert entry.details == {
        "rule": proposal.rule,
        "formulation": proposal.formulation,
    }
    assert len(journal.entries) == 1

    after = await service.propose_goals(project_id)
    assert len(after) == 1
    assert after[0].status == "rejected"
    assert after[0].rejected_by == actor.id
    assert after[0].rejected_at == entry.created_at
    assert after[0].rejection_reason == "не актуально"


@pytest.mark.asyncio
async def test_goal_proposal_reject_idempotent_and_unknown():
    project_id, service, journal = _goal_project()
    actor = gip()
    proposal = (await service.propose_goals(project_id))[0]

    first = await service.reject_proposal(
        project_id, proposal.id, actor_user_id=actor.id,
        actor_role=actor.role.value, reason="причина",
    )
    second = await service.reject_proposal(
        project_id, proposal.id, actor_user_id=actor.id,
        actor_role=actor.role.value, reason="другая",
    )

    assert first.id == second.id
    assert second.reason == "причина"
    assert len(journal.entries) == 1

    with pytest.raises(ProposalNotFoundError):
        await service.reject_proposal(
            project_id, uuid4(), actor_user_id=actor.id,
            actor_role=actor.role.value,
        )
    assert len(journal.entries) == 1


@pytest.mark.asyncio
async def test_goal_proposal_service_without_journal_repo_unchanged():
    project_id, _service, _journal = _goal_project()
    premise_repo = _ListRepo(
        [
            Premise(
                id=uuid4(),
                project_id=project_id,
                category=PremiseCategory.CONTRACT,
                name="Договор",
                data={"deadline": TODAY.isoformat()},
            )
        ]
    )
    service = GoalProposalService(premise_repo)
    proposals = await service.propose_goals(project_id)
    assert [p.status for p in proposals] == ["active"]
    with pytest.raises(RuntimeError):
        await service.reject_proposal(
            project_id, proposals[0].id, actor_user_id=None, actor_role=None
        )


# ---------- Решения ----------


def _decision_project():
    project_id = uuid4()
    goal = Goal(project_id=project_id, formulation="Цель", state=GoalState.PLAN)
    journal = FakeJournalRepository()
    service = DecisionProposalService(
        goal_repo=_ListRepo([goal]),
        decision_repo=_ListRepo([]),
        journal_repo=journal,
    )
    return project_id, service, journal


@pytest.mark.asyncio
async def test_decision_proposal_reject_marks_and_persists():
    project_id, service, journal = _decision_project()
    actor = gip()
    proposals = await service.propose_decisions(project_id)
    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal.status == "active"

    entry = await service.reject_proposal(
        project_id,
        proposal.id,
        actor_user_id=actor.id,
        actor_role=actor.role.value,
        reason="преждевременно",
    )

    assert entry.action == ACTION_REJECT_PROPOSAL
    assert entry.entity_type == ENTITY_DECISION_PROPOSAL
    assert entry.proposal_id == proposal.id
    assert entry.reason == "преждевременно"
    assert entry.details["rule"] == proposal.rule

    after = await service.propose_decisions(project_id)
    assert after[0].status == "rejected"
    assert after[0].rejected_by == actor.id
    assert after[0].rejection_reason == "преждевременно"

    again = await service.reject_proposal(
        project_id,
        proposal.id,
        actor_user_id=actor.id,
        actor_role=actor.role.value,
        reason="другая",
    )
    assert again.id == entry.id
    assert len(journal.entries) == 1


@pytest.mark.asyncio
async def test_decision_proposal_reject_unknown():
    project_id, service, journal = _decision_project()
    with pytest.raises(ProposalNotFoundError):
        await service.reject_proposal(
            project_id, uuid4(), actor_user_id=None, actor_role=None
        )
    assert journal.entries == []


# ---------- RFI-предложения (create/escalate) ----------


def _rfi_project():
    project_id = uuid4()
    rfi = Task(
        id=uuid4(),
        project_id=project_id,
        title="Просроченный RFI",
        is_rfi=True,
        rfi_state=RfiState.OPEN,
        rfi_due_date=TODAY - timedelta(days=2),
        rfi_cause_decision_id=uuid4(),
    )
    journal = FakeJournalRepository()
    service = RfiProposalService(
        decision_repo=_ListRepo([]),
        rfi_repo=_RfiRepo([rfi]),
        goal_repo=_ListRepo([]),
        journal_repo=journal,
    )
    return project_id, service, journal, rfi


@pytest.mark.asyncio
async def test_rfi_proposal_reject_marks_and_blocks_approval():
    project_id, service, journal, rfi = _rfi_project()
    actor = gip()
    proposals = await service.propose_rfis(project_id)
    assert len(proposals) == 1
    proposal = proposals[0]
    assert isinstance(proposal, RfiProposal)
    assert proposal.action == "escalate"
    assert proposal.status == "active"

    entry = await service.reject_proposal(
        project_id,
        proposal.id,
        actor_user_id=actor.id,
        actor_role=actor.role.value,
        reason="не сейчас",
    )

    assert entry.action == ACTION_REJECT_PROPOSAL
    assert entry.entity_type == ENTITY_RFI_PROPOSAL
    assert entry.proposal_id == proposal.id
    assert entry.details["action"] == "escalate"
    assert entry.details["rule"] == "rfi_просрочен"

    after = await service.propose_rfis(project_id)
    assert after[0].status == "rejected"
    assert after[0].rejected_by == actor.id
    assert after[0].rejection_reason == "не сейчас"

    with pytest.raises(ProposalConflictError):
        await service.ensure_proposal_approvable(project_id, proposal.id)
    # чужое/неизвестное предложение не блокируется
    await service.ensure_proposal_approvable(project_id, uuid4())
    await service.ensure_proposal_approvable(project_id, None)

    again = await service.reject_proposal(
        project_id,
        proposal.id,
        actor_user_id=actor.id,
        actor_role=actor.role.value,
        reason="другая",
    )
    assert again.id == entry.id
    assert len(journal.entries) == 1


@pytest.mark.asyncio
async def test_rfi_approval_records_trace_entry():
    project_id, service, journal, rfi = _rfi_project()
    actor = gip()
    proposal_id = uuid4()
    new_rfi_id = uuid4()

    await service.record_proposal_approval(
        project_id=project_id,
        rfi_id=new_rfi_id,
        proposal_id=proposal_id,
        actor=actor,
        details={"formulation": "Запрос ИД"},
    )

    assert len(journal.entries) == 1
    entry = journal.entries[0]
    assert entry.action == ACTION_APPROVE_FROM_PROPOSAL
    assert entry.entity_type == ENTITY_RFI
    assert entry.entity_id == new_rfi_id
    assert entry.proposal_id == proposal_id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == actor.role.value
    assert entry.details == {"formulation": "Запрос ИД"}


@pytest.mark.asyncio
async def test_rfi_proposal_reject_unknown():
    project_id, service, journal, _rfi = _rfi_project()
    with pytest.raises(ProposalNotFoundError):
        await service.reject_proposal(
            project_id, uuid4(), actor_user_id=None, actor_role=None
        )
    assert journal.entries == []


# ---------- MINOR-3: approve_from_proposal только при proposal_id ----------


def _approval_recorder(entity_type: str):
    """Сервис сущности + функция вызова record_proposal_approval.

    Возвращает (project_id, entity_id, журнал, record(proposal_id, actor)).
    """
    project_id = uuid4()
    entity_id = uuid4()
    journal = FakeJournalRepository()
    if entity_type == "goal":
        goal_service = GoalService(
            repo=AsyncMock(),
            premise_repo=AsyncMock(),
            journal_repo=journal,
        )

        async def record(proposal_id, actor):
            await goal_service.record_proposal_approval(
                project_id=project_id,
                goal_id=entity_id,
                proposal_id=proposal_id,
                actor=actor,
                details={"formulation": "F"},
            )
    elif entity_type == "decision":
        decision_service = DecisionService(
            repo=AsyncMock(),
            project_repo=AsyncMock(),
            premise_repo=AsyncMock(),
            goal_repo=AsyncMock(),
            journal_repo=journal,
        )

        async def record(proposal_id, actor):
            await decision_service.record_proposal_approval(
                project_id=project_id,
                decision_id=entity_id,
                proposal_id=proposal_id,
                actor=actor,
                details={"formulation": "F"},
            )
    else:
        rfi_proposal_service = RfiProposalService(
            decision_repo=_ListRepo([]),
            rfi_repo=_RfiRepo([]),
            goal_repo=_ListRepo([]),
            journal_repo=journal,
        )

        async def record(proposal_id, actor):
            await rfi_proposal_service.record_proposal_approval(
                project_id=project_id,
                rfi_id=entity_id,
                proposal_id=proposal_id,
                actor=actor,
                details={"formulation": "F"},
            )
    return project_id, entity_id, journal, record


_APPROVAL_ENTITIES = [
    ("goal", ENTITY_GOAL),
    ("decision", ENTITY_DECISION),
    ("rfi", ENTITY_RFI),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("entity_type", "expected_entity"), _APPROVAL_ENTITIES)
async def test_record_proposal_approval_without_proposal_id_writes_nothing(
    entity_type, expected_entity
):
    """proposal_id=None (legacy-клиент): approve_from_proposal не пишется."""
    _project_id, _entity_id, journal, record = _approval_recorder(entity_type)

    await record(None, gip())

    assert journal.entries == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("entity_type", "expected_entity"), _APPROVAL_ENTITIES)
async def test_record_proposal_approval_with_proposal_id_writes_single_entry(
    entity_type, expected_entity
):
    """proposal_id задан: ровно одна запись с тем же proposal_id и актором."""
    project_id, entity_id, journal, record = _approval_recorder(entity_type)
    actor = gip()
    proposal_id = uuid4()

    await record(proposal_id, actor)
    # Повторного вызова нет; проверяем ровно одну запись.
    assert len(journal.entries) == 1
    entry = journal.entries[0]
    assert entry.action == ACTION_APPROVE_FROM_PROPOSAL
    assert entry.entity_type == expected_entity
    assert entry.entity_id == entity_id
    assert entry.project_id == project_id
    assert entry.proposal_id == proposal_id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == actor.role.value
    assert entry.details == {"formulation": "F"}
    assert entry.created_at is not None
