"""Тесты ManagementDecisionService (5.2, тесты 23–25a, 14a/14b)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.decision_journal_repository import (
    SqlAlchemyDecisionJournalRepository,
)
from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.repositories.external_structure_resolver import (
    SqlAlchemyExternalStructureResolver,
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
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.spine_outbox_repo import (
    SqlAlchemySpineOutboxRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.domain.entities.decision_journal import (
    ENTITY_MANAGEMENT_DECISION,
)
from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.services.management_decision_service import (
    ManagementDecisionService,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.services.spine_sync_service import SpineSyncService
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineCallStatus,
    SpineOutboxStatus,
    UserRole,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_backlog_item,
    seed_project,
    seed_stage,
    seed_user,
)


class _DecisionBundle:
    def __init__(self, session, *, port: FakeSpinePort | None = None):
        self.session = session
        self.port = port if port is not None else FakeSpinePort()
        self.stage = SqlAlchemyReleaseStageRepository(session)
        self.milestone = SqlAlchemyReleaseStageMilestoneRepository(session)
        self.project = SqlAlchemyProjectRepository(session)
        self.backlog = SqlAlchemyBacklogItemRepository(session)
        self.link = SqlAlchemyExternalIdLinkRepository(session)
        self.log = SqlAlchemySpineCallLogRepository(session)
        self.user_repo = SqlAlchemyUserRepository(session)
        self.decision_repo = SqlAlchemyManagementDecisionRepository(session)
        self.plan_repo = SqlAlchemyImplementationPlanRepository(session)
        self.journal_repo = SqlAlchemyDecisionJournalRepository(session)
        self.outbox_repo = SqlAlchemySpineOutboxRepository(session)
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


@pytest.fixture
def bundle(spine_session):
    return _DecisionBundle(spine_session)


async def _seed_trace(bundle, *, with_item: bool = True):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    extra = await seed_backlog_item(
        bundle.session,
        project.id,
        stage.id,
        formulation="Элемент вне плана решения",
    )
    gip = await seed_user(bundle.session, UserRole.GIP)
    decision = await bundle.service.create_decision(
        project_id=project.id,
        release_stage_id=stage.id,
        formulation="Решение по составу работ этапа ПД",
        basis=ManagementDecisionBasis.RULE,
    )
    decision = await bundle.service.approve(decision.id, gip)
    plan = await bundle.service.create_plan(decision.id)
    if with_item:
        await bundle.service.add_plan_item(
            plan.id,
            backlog_item_id=item.id,
            plan_start_date=date(2026, 2, 1),
            plan_end_date=date(2026, 3, 1),
            man_hours=Decimal("40.00"),
            dod_criteria=["Документация передана в СОД"],
            priority=1,
            order_index=1,
        )
        plan = await bundle.service.mark_plan_ready(plan.id)
    return project, stage, item, extra, gip, decision, plan


@pytest.mark.asyncio(loop_scope="function")
async def test_status_forward_only(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(bundle)

    k1, k2, sent = await bundle.service.send(decision.id, gip)
    assert sent.status == ManagementDecisionStatus.SENT

    implemented = await bundle.service.mark_implemented(decision.id, gip)
    assert implemented.status == ManagementDecisionStatus.IMPLEMENTED
    verified = await bundle.service.mark_verified(decision.id, gip)
    assert verified.status == ManagementDecisionStatus.VERIFIED

    with pytest.raises(ValueError):
        await bundle.service.mark_implemented(decision.id, gip)
    with pytest.raises(ValueError):
        await bundle.service.approve(decision.id, gip)
    with pytest.raises(PermissionError):
        designer = await seed_user(bundle.session, UserRole.OBSERVER)
        await bundle.service.mark_verified(decision.id, designer)


@pytest.mark.asyncio(loop_scope="function")
async def test_send_without_trace_rejected(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(
        bundle, with_item=False
    )
    with pytest.raises(ValueError) as exc:
        await bundle.service.send(decision.id, gip)
    assert "без следа" in str(exc.value)

    # План есть, но DoD пуст — тоже отказ.
    with pytest.raises(ValueError):
        await bundle.service.add_plan_item(
            plan.id,
            backlog_item_id=item.id,
            plan_start_date=date(2026, 2, 1),
            plan_end_date=date(2026, 3, 1),
            man_hours=Decimal("10.00"),
            dod_criteria=[],
        )
    with pytest.raises(ValueError):
        await bundle.service.add_plan_item(
            plan.id,
            backlog_item_id=item.id,
            plan_start_date=date(2026, 3, 1),
            plan_end_date=date(2026, 2, 1),
            man_hours=Decimal("10.00"),
            dod_criteria=["DoD"],
        )
    with pytest.raises(ValueError):
        await bundle.service.add_plan_item(
            plan.id,
            backlog_item_id=item.id,
            plan_start_date=date(2026, 2, 1),
            plan_end_date=date(2026, 3, 1),
            man_hours=Decimal("0"),
            dod_criteria=["DoD"],
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_send_with_trace_marks_sent(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(bundle)
    k1, k2, sent = await bundle.service.send(decision.id, gip)
    assert k1.status == SpineCallStatus.OK
    assert sent.status == ManagementDecisionStatus.SENT
    assert sent.sent_at is not None
    stored_plan = await bundle.plan_repo.get(plan.id)
    assert stored_plan.status.value == "sent"


@pytest.mark.asyncio(loop_scope="function")
async def test_send_trace_only_does_not_push_stage_drafts(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(bundle)
    await bundle.service.send(decision.id, gip)
    sent_payload = bundle.port.calls[0].payload
    assert len(sent_payload["items"]) == 1

    # /sync (mode=all) отправляет весь состав, включая элементы вне плана.
    await bundle.sync.push_backlog_items(stage.id, mode="all")
    full_payload = bundle.port.calls[-1].payload
    assert len(full_payload["items"]) == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_partial_success_k1_ok_k2_fail(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(bundle)
    bundle.port.raise_for["K2"] = SpineUnavailableError("k2 down")

    k1, k2, sent = await bundle.service.send(decision.id, gip)
    assert k1.status == SpineCallStatus.OK
    assert sent.status == ManagementDecisionStatus.SENT
    assert k2.outbox_id is not None
    entry = await bundle.outbox_repo.get_by_call_key(k2.call_key)
    assert entry.status == SpineOutboxStatus.PENDING


@pytest.mark.asyncio(loop_scope="function")
async def test_partial_success_k1_fail_k2_ok(bundle):
    project, stage, item, extra, gip, decision, plan = await _seed_trace(bundle)
    bundle.port.raise_for["K1"] = SpineUnavailableError("k1 down")

    k1, k2, sent = await bundle.service.send(decision.id, gip)
    assert k1.outbox_id is not None
    assert sent.status == ManagementDecisionStatus.APPROVED
    entry = await bundle.outbox_repo.get_by_call_key(k1.call_key)
    assert entry.status == SpineOutboxStatus.PENDING
    # Отказ K1 не пишет переход в sent: в журнале только proposed/approved.
    entries = await bundle.journal_repo.list_transitions(
        entity_type=ENTITY_MANAGEMENT_DECISION, entity_id=decision.id
    )
    assert [e.to_status for e in entries] == ["proposed", "approved"]
