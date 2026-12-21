"""DB-тесты G-B05/G-B06 (PostgreSQL, SAVEPOINT-откат через `spine_session`).

Проверяют реальные репозитории и сервисы поверх PostgreSQL:
* `decision_journal` и `rfi_escalation_proposals` (JSONB, enum, фильтры);
* сценарий G-B05 end-to-end: run не меняет rfi_state, confirm эскалирует
  ровно один раз и пишет след, reject не меняет состояние;
* историю переходов ManagementDecision (proposed→approved→…).

Требуют доступную БД (тестовая база, напр. `test_mpi_wave0_rfi`); без неё
модуль падает на подключении, как остальные DB-тесты пакета.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.db.repositories.agent_log_repository import (
    SqlAlchemyAgentLogRepository,
)
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.decision_journal_repository import (
    SqlAlchemyDecisionJournalRepository,
    SqlAlchemyRfiEscalationProposalRepository,
)
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.repositories.external_structure_resolver import (
    SqlAlchemyExternalStructureResolver,
)
from backend.src.adapters.db.repositories.goal_repository import (
    SqlAlchemyGoalRepository,
)
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.rfi_repository import (
    SqlAlchemyRfiRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.spine_outbox_repo import (
    SqlAlchemySpineOutboxRepository,
)
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.decision_journal import (
    ACTION_REJECT_PROPOSAL,
    ACTION_STATUS_TRANSITION,
    ENTITY_GOAL_PROPOSAL,
    ENTITY_MANAGEMENT_DECISION,
    DecisionJournalEntry,
    RfiEscalationItem,
    RfiEscalationProposal,
)
from backend.src.domain.services.management_decision_service import (
    ManagementDecisionService,
)
from backend.src.domain.services.rfi_agent_service import RfiAgentService
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.services.spine_sync_service import SpineSyncService
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    RfiEscalationProposalStatus,
    RfiState,
    UserRole,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_project,
    seed_stage,
    seed_user,
)

TODAY = date(2026, 12, 22)


# ---------- decision_journal: репозиторий ----------


@pytest.mark.asyncio(loop_scope="function")
async def test_journal_repository_roundtrip_and_filters(spine_session):
    session = spine_session
    repo = SqlAlchemyDecisionJournalRepository(session)
    project = await seed_project(session)
    actor = await seed_user(session, UserRole.GIP)
    proposal_id = uuid4()
    goal_id = uuid4()

    reject = await repo.save(
        DecisionJournalEntry(
            project_id=project.id,
            action=ACTION_REJECT_PROPOSAL,
            entity_type=ENTITY_GOAL_PROPOSAL,
            entity_id=proposal_id,
            proposal_id=proposal_id,
            actor_user_id=actor.id,
            actor_role=actor.role.value,
            reason="не актуально",
            details={"rule": "договор_срок"},
        )
    )
    approve = await repo.save(
        DecisionJournalEntry(
            project_id=project.id,
            action="approve_from_proposal",
            entity_type="goal",
            entity_id=goal_id,
            proposal_id=proposal_id,
            actor_user_id=actor.id,
            actor_role=actor.role.value,
            details={"formulation": "Цель"},
        )
    )

    assert reject.created_at is not None
    assert approve.created_at is not None
    recent = await repo.list_recent(project_id=project.id)
    assert {e.id for e in recent} == {reject.id, approve.id}

    filtered = await repo.list_recent(
        project_id=project.id, action="approve_from_proposal"
    )
    assert [e.id for e in filtered] == [approve.id]
    assert filtered[0].proposal_id == proposal_id
    assert filtered[0].details == {"formulation": "Цель"}
    assert filtered[0].actor_user_id == actor.id
    assert filtered[0].actor_role == UserRole.GIP.value

    latest = await repo.latest_rejection(
        project_id=project.id, proposal_id=proposal_id
    )
    assert latest is not None and latest.id == reject.id
    assert latest.reason == "не актуально"

    rejections = await repo.list_rejections(
        project_id=project.id, entity_types=(ENTITY_GOAL_PROPOSAL,)
    )
    assert [e.id for e in rejections] == [reject.id]
    assert (
        await repo.list_rejections(
            project_id=project.id, entity_types=("rfi_proposal",)
        )
        == []
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_journal_transitions_keep_order(spine_session):
    session = spine_session
    repo = SqlAlchemyDecisionJournalRepository(session)
    project = await seed_project(session)
    actor = await seed_user(session, UserRole.GIP)
    decision_id = uuid4()
    for from_status, to_status in (
        (None, "proposed"),
        ("proposed", "approved"),
        ("approved", "sent"),
    ):
        await repo.save(
            DecisionJournalEntry(
                project_id=project.id,
                action=ACTION_STATUS_TRANSITION,
                entity_type=ENTITY_MANAGEMENT_DECISION,
                entity_id=decision_id,
                actor_user_id=actor.id,
                actor_role=actor.role.value,
                from_status=from_status,
                to_status=to_status,
            )
        )

    transitions = await repo.list_transitions(
        entity_type=ENTITY_MANAGEMENT_DECISION, entity_id=decision_id
    )

    assert [t.to_status for t in transitions] == [
        "proposed",
        "approved",
        "sent",
    ]
    assert transitions[0].from_status is None
    assert transitions[1].from_status == "proposed"


# ---------- rfi_escalation_proposals: репозиторий ----------


@pytest.mark.asyncio(loop_scope="function")
async def test_escalation_proposal_repository_roundtrip(spine_session):
    session = spine_session
    repo = SqlAlchemyRfiEscalationProposalRepository(session)
    project = await seed_project(session)
    actor = await seed_user(session, UserRole.GIP)
    rfi_id = uuid4()
    proposal = await repo.save(
        RfiEscalationProposal(
            project_id=project.id,
            created_by=actor.id,
            items=[
                RfiEscalationItem(
                    rfi_id=rfi_id,
                    title="RFI",
                    rfi_state="open",
                    rfi_due_date="2026-12-01",
                    days_overdue=21,
                    basis="Просрочка: срок ответа 2026-12-01; статус «open»",
                    consequence="После подтверждения — escalated",
                    cause_type="decision",
                    cause_id=uuid4(),
                )
            ],
        )
    )

    loaded = await repo.get(proposal.id)
    assert loaded is not None
    assert loaded.status is RfiEscalationProposalStatus.PROPOSED
    assert loaded.created_at is not None
    assert len(loaded.items) == 1
    assert loaded.items[0].rfi_id == rfi_id
    assert loaded.items[0].days_overdue == 21
    assert loaded.items[0].cause_type == "decision"
    assert loaded.items[0].basis.startswith("Просрочка")

    locked = await repo.get_for_update(proposal.id)
    assert locked is not None and locked.id == proposal.id

    listed = await repo.list_by_project(
        project.id, status=RfiEscalationProposalStatus.PROPOSED
    )
    assert [p.id for p in listed] == [proposal.id]
    assert (
        await repo.list_by_project(
            project.id, status=RfiEscalationProposalStatus.CONFIRMED
        )
        == []
    )

    loaded.status = RfiEscalationProposalStatus.REJECTED
    loaded.reason = "не сейчас"
    saved = await repo.save(loaded)
    assert saved.status is RfiEscalationProposalStatus.REJECTED
    assert saved.reason == "не сейчас"
    assert saved.outcome is None


# ---------- G-B05: сценарий run → confirm / reject на PostgreSQL ----------


def _build_agent(session):
    project_repo = SqlAlchemyProjectRepository(session)
    task_repo = SqlAlchemyTaskRepository(session)
    decision_repo = SqlAlchemyDecisionRepository(session)
    goal_repo = SqlAlchemyGoalRepository(session)
    rfi_repo = SqlAlchemyRfiRepository(session)
    rfi_service = RfiService(
        task_repo=task_repo,
        project_repo=project_repo,
        decision_repo=decision_repo,
        goal_repo=goal_repo,
        rfi_repo=rfi_repo,
    )
    journal_repo = SqlAlchemyDecisionJournalRepository(session)
    proposal_repo = SqlAlchemyRfiEscalationProposalRepository(session)
    return RfiAgentService(
        rfi_service=rfi_service,
        log_repo=SqlAlchemyAgentLogRepository(session),
        proposal_repo=proposal_repo,
        journal_repo=journal_repo,
    )


async def _seed_overdue_rfi(session, project_id):
    decision = await SqlAlchemyDecisionRepository(session).save(
        Decision(project_id=project_id, formulation="Решение по RFI")
    )
    rfi_service = RfiService(
        task_repo=SqlAlchemyTaskRepository(session),
        project_repo=SqlAlchemyProjectRepository(session),
        decision_repo=SqlAlchemyDecisionRepository(session),
        goal_repo=SqlAlchemyGoalRepository(session),
        rfi_repo=SqlAlchemyRfiRepository(session),
    )
    return await rfi_service.create(
        project_id=project_id,
        title="Просроченный RFI",
        rfi_cause_decision_id=decision.id,
        rfi_due_date=TODAY - timedelta(days=3),
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_run_proposes_without_mutation_then_confirm_escalates(
    spine_session,
):
    session = spine_session
    project = await seed_project(session)
    gip = await seed_user(session, UserRole.GIP)
    rfi = await _seed_overdue_rfi(session, project.id)
    agent = _build_agent(session)
    task_repo = SqlAlchemyTaskRepository(session)
    journal_repo = SqlAlchemyDecisionJournalRepository(session)

    result = await agent.run(
        project.id, actor_user_id=gip.id, today=TODAY
    )

    assert result.status == "proposed"
    assert result.proposal_id is not None
    assert [i.rfi_id for i in result.items] == [rfi.id]
    reloaded = await task_repo.get_by_id(rfi.id)
    assert reloaded.rfi_state is RfiState.OPEN  # без подтверждения не меняется

    propose_entries = await journal_repo.list_recent(
        project_id=project.id, action="propose_escalation"
    )
    assert len(propose_entries) == 1
    assert propose_entries[0].proposal_id == result.proposal_id

    confirmed = await agent.confirm(
        project.id,
        result.proposal_id,
        user=gip,
        reason="просрочка критична",
        today=TODAY,
    )

    assert confirmed.status is RfiEscalationProposalStatus.CONFIRMED
    assert confirmed.decided_by == gip.id
    assert confirmed.outcome["escalated_count"] == 1
    reloaded = await task_repo.get_by_id(rfi.id)
    assert reloaded.rfi_state is RfiState.ESCALATED

    confirm_entries = await journal_repo.list_recent(
        project_id=project.id, action="confirm_escalation"
    )
    assert len(confirm_entries) == 1
    entry = confirm_entries[0]
    assert entry.actor_user_id == gip.id
    assert entry.actor_role == UserRole.GIP.value
    assert entry.reason == "просрочка критична"
    assert entry.from_status == "proposed"
    assert entry.to_status == "confirmed"
    assert entry.details["outcome"]["escalated_count"] == 1

    # повторное подтверждение идемпотентно (новых записей журнала нет)
    again = await agent.confirm(
        project.id, result.proposal_id, user=gip, today=TODAY
    )
    assert again.status is RfiEscalationProposalStatus.CONFIRMED
    assert (
        len(
            await journal_repo.list_recent(
                project_id=project.id, action="confirm_escalation"
            )
        )
        == 1
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_reject_persists_and_rfi_unchanged(spine_session):
    session = spine_session
    project = await seed_project(session)
    gip = await seed_user(session, UserRole.GIP)
    rfi = await _seed_overdue_rfi(session, project.id)
    agent = _build_agent(session)
    task_repo = SqlAlchemyTaskRepository(session)
    journal_repo = SqlAlchemyDecisionJournalRepository(session)
    run = await agent.run(project.id, actor_user_id=gip.id, today=TODAY)

    rejected = await agent.reject(
        project.id, run.proposal_id, user=gip, reason="ждём ответа"
    )

    assert rejected.status is RfiEscalationProposalStatus.REJECTED
    assert rejected.reason == "ждём ответа"
    reloaded = await task_repo.get_by_id(rfi.id)
    assert reloaded.rfi_state is RfiState.OPEN

    # отклонённое предложение видно после перезагрузки со следом решения
    proposals = await agent.list_proposals(project.id)
    assert len(proposals) == 1
    assert proposals[0].status is RfiEscalationProposalStatus.REJECTED
    assert proposals[0].decided_by == gip.id
    assert proposals[0].decided_at is not None

    entries = await journal_repo.list_recent(
        project_id=project.id, action="reject_escalation"
    )
    assert len(entries) == 1
    assert entries[0].reason == "ждём ответа"
    assert entries[0].to_status == "rejected"


# ---------- G-B06: история переходов ManagementDecision ----------


class _DecisionBundle:
    def __init__(self, session):
        self.session = session
        self.port = FakeSpinePort()
        self.stage = SqlAlchemyReleaseStageRepository(session)
        self.milestone = SqlAlchemyReleaseStageMilestoneRepository(session)
        self.project = SqlAlchemyProjectRepository(session)
        self.backlog = SqlAlchemyBacklogItemRepository(session)
        self.link = SqlAlchemyExternalIdLinkRepository(session)
        self.log = SqlAlchemySpineCallLogRepository(session)
        self.user_repo = SqlAlchemyUserRepository(session)
        self.decision_repo = SqlAlchemyManagementDecisionRepository(session)
        self.plan_repo = SqlAlchemyImplementationPlanRepository(session)
        self.outbox_repo = SqlAlchemySpineOutboxRepository(session)
        self.journal_repo = SqlAlchemyDecisionJournalRepository(session)
        self.call = SpineCallService(port=self.port, log_repo=self.log)
        self.outbox = SpineOutboxService(
            outbox_repo=self.outbox_repo,
            link_repo=self.link,
            decision_repo=self.decision_repo,
            plan_repo=self.plan_repo,
            call_service=self.call,
        )
        self.sync = SpineSyncService(
            stage_repo=self.stage,
            milestone_repo=self.milestone,
            project_repo=self.project,
            backlog_repo=self.backlog,
            link_repo=self.link,
            log_repo=self.log,
            user_repo=self.user_repo,
            call_service=self.call,
            outbox_service=self.outbox,
            resolver=SqlAlchemyExternalStructureResolver(session),
        )
        self.service = ManagementDecisionService(
            decision_repo=self.decision_repo,
            plan_repo=self.plan_repo,
            backlog_repo=self.backlog,
            stage_repo=self.stage,
            sync_service=self.sync,
            journal_repo=self.journal_repo,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_management_decision_transitions_recorded(spine_session):
    bundle = _DecisionBundle(spine_session)
    project = await seed_project(spine_session)
    stage = await seed_stage(spine_session, project.id)
    gip = await seed_user(spine_session, UserRole.GIP)

    decision = await bundle.service.create_decision(
        project_id=project.id,
        release_stage_id=stage.id,
        formulation="Решение по составу работ этапа ПД",
        basis=ManagementDecisionBasis.RULE,
        created_by=gip.id,
    )
    approved = await bundle.service.approve(
        decision.id, gip, reason="согласовано ГИП"
    )
    assert approved.status.value == "approved"

    transitions = await bundle.journal_repo.list_transitions(
        entity_type=ENTITY_MANAGEMENT_DECISION, entity_id=decision.id
    )
    assert [(t.from_status, t.to_status) for t in transitions] == [
        (None, "proposed"),
        ("proposed", "approved"),
    ]
    assert transitions[0].actor_user_id == gip.id
    assert transitions[1].actor_user_id == gip.id
    assert transitions[1].actor_role == UserRole.GIP.value
    assert transitions[1].reason == "согласовано ГИП"

    # необоснованный переход (не из proposed) не пишет новую запись
    with pytest.raises(ValueError):
        await bundle.service.approve(decision.id, gip)
    assert (
        len(
            await bundle.journal_repo.list_transitions(
                entity_type=ENTITY_MANAGEMENT_DECISION,
                entity_id=decision.id,
            )
        )
        == 2
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_approval_trace_columns_persisted(spine_session):
    """След «утверждено из предложения» читается из goal/decision/RFI."""
    from backend.src.domain.entities.goal import Goal
    from backend.src.domain.entities.task import Task

    session = spine_session
    project = await seed_project(session)
    actor = await seed_user(session, UserRole.GIP)
    proposal_id = uuid4()
    now = datetime.now(UTC)

    goal = await SqlAlchemyGoalRepository(session).save(
        Goal(
            project_id=project.id,
            formulation="Цель из предложения",
            source_proposal_id=proposal_id,
            proposal_approved_by=actor.id,
            proposal_approved_at=now,
        )
    )
    loaded_goal = await SqlAlchemyGoalRepository(session).get_by_id(goal.id)
    assert loaded_goal is not None
    assert loaded_goal.source_proposal_id == proposal_id
    assert loaded_goal.proposal_approved_by == actor.id
    assert loaded_goal.proposal_approved_at == now

    decision_repo = SqlAlchemyDecisionRepository(session)
    decision = await decision_repo.save(
        Decision(
            project_id=project.id,
            formulation="Решение из предложения",
            source_proposal_id=proposal_id,
            proposal_approved_by=actor.id,
            proposal_approved_at=now,
        )
    )
    loaded_decision = await decision_repo.get_by_id(decision.id)
    assert loaded_decision is not None
    assert loaded_decision.source_proposal_id == proposal_id
    assert loaded_decision.proposal_approved_by == actor.id
    assert loaded_decision.proposal_approved_at == now

    cause = await decision_repo.save(
        Decision(project_id=project.id, formulation="Причина RFI")
    )
    task_repo = SqlAlchemyTaskRepository(session)
    rfi = await task_repo.save(
        Task(
            project_id=project.id,
            title="RFI из предложения",
            is_rfi=True,
            rfi_cause_decision_id=cause.id,
            rfi_state=RfiState.OPEN,
            source_proposal_id=proposal_id,
            proposal_approved_by=actor.id,
            proposal_approved_at=now,
        )
    )
    loaded_rfi = await task_repo.get_by_id(rfi.id)
    assert loaded_rfi is not None
    assert loaded_rfi.source_proposal_id == proposal_id
    assert loaded_rfi.proposal_approved_by == actor.id
    assert loaded_rfi.proposal_approved_at == now

    # у обычной сущности след пуст
    plain = await SqlAlchemyGoalRepository(session).save(
        Goal(project_id=project.id, formulation="Обычная цель")
    )
    loaded_plain = await SqlAlchemyGoalRepository(session).get_by_id(plain.id)
    assert loaded_plain is not None
    assert loaded_plain.source_proposal_id is None
    assert loaded_plain.proposal_approved_by is None
    assert loaded_plain.proposal_approved_at is None
