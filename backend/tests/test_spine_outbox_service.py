"""Тесты SpineOutboxService (шаг 5.2, тесты 9–14, 16a–16e)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.spine_outbox_repo import (
    SqlAlchemySpineOutboxRepository,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpineResponse,
    SpineUnavailableError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ImplementationPlanStatus,
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineCallStatus,
    SpineContract,
    SpineOutboxStatus,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    ok_response,
    seed_backlog_item,
    seed_project,
    seed_stage,
)


class _OutboxBundle:
    def __init__(self, session, port=None):
        self.session = session
        self.port = port or FakeSpinePort()
        self.outbox_repo = SqlAlchemySpineOutboxRepository(session)
        self.link_repo = SqlAlchemyExternalIdLinkRepository(session)
        self.decision_repo = SqlAlchemyManagementDecisionRepository(session)
        self.plan_repo = SqlAlchemyImplementationPlanRepository(session)
        self.log_repo = SqlAlchemySpineCallLogRepository(session)
        self.call_service = SpineCallService(
            port=self.port, log_repo=self.log_repo
        )
        self.service = SpineOutboxService(
            outbox_repo=self.outbox_repo,
            link_repo=self.link_repo,
            decision_repo=self.decision_repo,
            plan_repo=self.plan_repo,
            call_service=self.call_service,
            max_attempts=5,
            backoff_base_seconds=60,
            backoff_max_seconds=3600,
        )


@pytest.fixture
def bundle(spine_session):
    return _OutboxBundle(spine_session)


def _entry(
    *,
    call_key: str | None = None,
    contract: SpineContract = SpineContract.K1,
    mode: str = "all",
    external_ids: list[str] | None = None,
    decision_id=None,
    plan_id=None,
    max_attempts: int = 5,
) -> SpineOutboxEntry:
    return SpineOutboxEntry(
        contract=contract,
        method="POST",
        path="/projects/P/backlog/sync/",
        payload={"items": []},
        payload_version="k1-backlog-v1",
        call_key=call_key or f"call:{uuid4().hex}",
        mode=mode,
        external_ids=external_ids or ["GIP-BI-1"],
        management_decision_id=decision_id,
        implementation_plan_id=plan_id,
        max_attempts=max_attempts,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_enqueue_dedup_by_call_key(bundle):
    entry = _entry(call_key="call:same")
    first = await bundle.service.enqueue(entry)
    second = await bundle.service.enqueue(_entry(call_key="call:same"))
    assert first.id == second.id
    counts = await bundle.outbox_repo.count_by_status()
    assert counts.get("pending") == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_enqueue_after_sent_no_duplicate(bundle):
    entry = await bundle.service.enqueue(_entry(call_key="call:sent"))
    await bundle.outbox_repo.mark_sent(entry.id)
    again = await bundle.service.enqueue(_entry(call_key="call:sent"))
    assert again.id == entry.id
    counts = await bundle.outbox_repo.count_by_status()
    assert counts.get("sent") == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_process_due_success_marks_sent(bundle):
    bundle.port.responses["K1"] = ok_response()
    await bundle.service.enqueue(_entry(call_key="call:ok"))
    result = await bundle.service.process_due()
    assert result.sent == 1
    stored = await bundle.outbox_repo.get_by_call_key("call:ok")
    assert stored.status == SpineOutboxStatus.SENT
    logs = await bundle.log_repo.list_recent(10)
    assert any(e.status.value == "ok" for e in logs)


@pytest.mark.asyncio(loop_scope="function")
async def test_process_due_failure_backoff(bundle):
    bundle.port.raise_for["K1"] = SpineUnavailableError("down")
    await bundle.service.enqueue(_entry(call_key="call:fail"))
    result = await bundle.service.process_due()
    assert result.failed == 1
    stored = await bundle.outbox_repo.get_by_call_key("call:fail")
    assert stored.status == SpineOutboxStatus.PENDING
    assert stored.attempts == 1
    assert stored.next_attempt_at is not None


@pytest.mark.asyncio(loop_scope="function")
async def test_process_due_dead_after_limit(bundle):
    bundle.port.raise_for["K1"] = SpineUnavailableError("down")
    await bundle.service.enqueue(_entry(call_key="call:dead", max_attempts=1))
    result = await bundle.service.process_due()
    assert result.dead == 1
    stored = await bundle.outbox_repo.get_by_call_key("call:dead")
    assert stored.status == SpineOutboxStatus.DEAD
    assert stored.last_error


@pytest.mark.asyncio(loop_scope="function")
async def test_outbox_sent_updates_decision_status(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    decision = await bundle.decision_repo.save(
        ManagementDecision(
            project_id=project.id,
            release_stage_id=stage.id,
            formulation="Решение по составу работ этапа",
            basis=ManagementDecisionBasis.BI_SLICE,
            status=ManagementDecisionStatus.APPROVED,
        )
    )
    plan = await bundle.plan_repo.save(
        ImplementationPlan(
            management_decision_id=decision.id,
            payload_version="k1-backlog-v1",
            status=ImplementationPlanStatus.READY,
        )
    )
    bundle.port.responses["K1"] = ok_response()
    await bundle.service.enqueue(
        _entry(
            call_key="call:trace",
            mode="trace",
            decision_id=decision.id,
            plan_id=plan.id,
        )
    )
    await bundle.service.process_due()

    stored_decision = await bundle.decision_repo.get(decision.id)
    stored_plan = await bundle.plan_repo.get(plan.id)
    assert stored_decision.status == ManagementDecisionStatus.SENT
    assert stored_plan.status == ImplementationPlanStatus.SENT


@pytest.mark.asyncio(loop_scope="function")
async def test_new_push_supersedes_stale_pending(bundle):
    await bundle.service.enqueue(_entry(call_key="call:v1"))
    await bundle.service.enqueue(_entry(call_key="call:v2"))
    removed = await bundle.outbox_repo.supersede_pending(
        SpineContract.K1, ["GIP-BI-1"], "call:v2", mode="all", decision_id=None
    )
    assert removed == 1
    v1 = await bundle.outbox_repo.get_by_call_key("call:v1")
    v2 = await bundle.outbox_repo.get_by_call_key("call:v2")
    assert v1.status == SpineOutboxStatus.DEAD
    assert v2.status == SpineOutboxStatus.PENDING


async def _seed_decision(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    decision = await bundle.decision_repo.save(
        ManagementDecision(
            project_id=project.id,
            release_stage_id=stage.id,
            formulation="Решение для проверки очереди",
            basis=ManagementDecisionBasis.RULE,
            status=ManagementDecisionStatus.APPROVED,
        )
    )
    plan = await bundle.plan_repo.save(
        ImplementationPlan(
            management_decision_id=decision.id,
            payload_version="k1-backlog-v1",
            status=ImplementationPlanStatus.READY,
        )
    )
    return decision, plan


@pytest.mark.asyncio(loop_scope="function")
async def test_supersede_keeps_other_decision_pending(bundle):
    decision, plan = await _seed_decision(bundle)
    await bundle.service.enqueue(
        _entry(
            call_key="call:trace",
            mode="trace",
            decision_id=decision.id,
            plan_id=plan.id,
        )
    )
    await bundle.service.enqueue(_entry(call_key="call:all", mode="all"))
    await bundle.outbox_repo.supersede_pending(
        SpineContract.K1, ["GIP-BI-1"], "call:all", mode="all", decision_id=None
    )
    trace = await bundle.outbox_repo.get_by_call_key("call:trace")
    assert trace.status == SpineOutboxStatus.PENDING


@pytest.mark.asyncio(loop_scope="function")
async def test_supersede_does_not_kill_full_delivery(bundle):
    decision, plan = await _seed_decision(bundle)
    await bundle.service.enqueue(_entry(call_key="call:all", mode="all"))
    await bundle.service.enqueue(
        _entry(
            call_key="call:trace",
            mode="trace",
            decision_id=decision.id,
            plan_id=plan.id,
        )
    )
    await bundle.outbox_repo.supersede_pending(
        SpineContract.K1,
        ["GIP-BI-1"],
        "call:trace",
        mode="trace",
        decision_id=decision.id,
    )
    full = await bundle.outbox_repo.get_by_call_key("call:all")
    assert full.status == SpineOutboxStatus.PENDING


@pytest.mark.asyncio(loop_scope="function")
async def test_supersede_covers_in_flight(bundle):
    await bundle.service.enqueue(_entry(call_key="call:inflight", mode="all"))
    claimed = await bundle.outbox_repo.claim_due()
    assert claimed[0].status == SpineOutboxStatus.IN_FLIGHT
    removed = await bundle.outbox_repo.supersede_pending(
        SpineContract.K1,
        ["GIP-BI-1"],
        "call:new",
        mode="all",
        decision_id=None,
    )
    assert removed == 1
    stored = await bundle.outbox_repo.get_by_call_key("call:inflight")
    assert stored.status == SpineOutboxStatus.DEAD


@pytest.mark.asyncio(loop_scope="function")
async def test_dead_revived_by_force_sync(bundle):
    bundle.port.raise_for["K1"] = SpineUnavailableError("down")
    await bundle.service.enqueue(_entry(call_key="call:revive", max_attempts=1))
    await bundle.service.process_due()
    stored = await bundle.outbox_repo.get_by_call_key("call:revive")
    assert stored.status == SpineOutboxStatus.DEAD

    revived = await bundle.service.reset_dead("call:revive")
    assert revived is True
    stored = await bundle.outbox_repo.get_by_call_key("call:revive")
    assert stored.status == SpineOutboxStatus.PENDING
    assert stored.attempts == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_registry_updated_after_outbox_delivery(bundle):
    from sqlalchemy import update as sa_update

    from backend.src.adapters.db.models.spine_outbox import SpineOutboxModel

    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    update = {
        "external_id": "GIP-BI-77",
        "object_type": ExternalIdObjectType.BACKLOG_ITEM.value,
        "object_id": str(item.id),
        "payload_version": "k1-backlog-v1.abc",
        "payload_hash": "hash-77",
    }
    bundle.port.responses["K1"] = ok_response()
    stored = await bundle.service.enqueue(
        _entry(
            call_key="call:registry",
            external_ids=["GIP-BI-77"],
            mode="all",
        )
    )
    await bundle.session.execute(
        sa_update(SpineOutboxModel)
        .where(SpineOutboxModel.id == stored.id)
        .values(registry_updates=[update])
    )
    await bundle.service.process_due()

    links = await bundle.link_repo.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, item.id
    )
    assert any(link.external_id == "GIP-BI-77" for link in links)


@pytest.mark.asyncio(loop_scope="function")
async def test_process_due_never_raises(bundle):
    """Любая ошибка разбора строки не выходит наружу (аудит 5.2)."""
    await bundle.service.enqueue(_entry(call_key="call:boom"))

    async def _boom(entry, result):
        raise RuntimeError("unexpected boom")

    bundle.service._process_one = _boom  # type: ignore[method-assign]
    result = await bundle.service.process_due()

    assert result.failed == 1
    assert result.dead == 0
    assert result.errors
    stored = await bundle.outbox_repo.get_by_call_key("call:boom")
    assert stored.status == SpineOutboxStatus.PENDING
    assert stored.attempts == 1
    assert "RuntimeError" in (stored.last_error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_process_due_claim_error_never_raises():
    """Ошибка claim_due не выходит наружу: результат с errors (план §6.3)."""

    class _BrokenOutboxRepo:
        async def claim_due(self, limit: int = 10):  # pragma: no cover - бросает
            raise RuntimeError("db is down")

    service = SpineOutboxService(
        outbox_repo=_BrokenOutboxRepo(),
        link_repo=object(),
        decision_repo=object(),
        plan_repo=object(),
        call_service=object(),
    )
    result = await service.process_due()

    assert result.processed == 0
    assert result.sent == 0
    assert result.errors
    assert "claim_due" in result.errors[0]
    assert "RuntimeError" in result.errors[0]

@pytest.mark.asyncio(loop_scope="function")
async def test_count_by_status_has_all_keys_on_empty(bundle):
    """Пустая очередь: health-панель получает все четыре ключа с нулями."""
    counts = await bundle.outbox_repo.count_by_status()
    assert counts == {"pending": 0, "in_flight": 0, "sent": 0, "dead": 0}


@pytest.mark.asyncio(loop_scope="function")
async def test_outbox_delivery_keeps_rejected_element_undelivered(bundle):
    """Аудит К1 (B1): отклонённый элемент не фиксируется в реестре и из очереди."""
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    accepted = await seed_backlog_item(bundle.session, project.id, stage.id)
    rejected = await seed_backlog_item(
        bundle.session, project.id, stage.id, formulation="Отклонённый элемент"
    )
    entry = _entry(
        call_key="call:partial",
        external_ids=["gip-backlog-acc00001", "gip-backlog-rej00001"],
    )
    entry.registry_updates = [
        {
            "external_id": "gip-backlog-acc00001",
            "object_type": "backlog_item",
            "object_id": str(accepted.id),
            "payload_version": "k1-backlog-v1.acc",
            "payload_hash": "a" * 64,
        },
        {
            "external_id": "gip-backlog-rej00001",
            "object_type": "backlog_item",
            "object_id": str(rejected.id),
            "payload_version": "k1-backlog-v1.rej",
            "payload_hash": "b" * 64,
        },
    ]
    bundle.port.responses["K1"] = SpineResponse(
        final_status=SpineCallStatus.OK,
        http_status=200,
        body={
            "status": "partial",
            "accepted": 1,
            "rejected": [
                {
                    "external_id": "gip-backlog-rej00001",
                    "reason": "unknown_section_code",
                }
            ],
        },
        error=None,
        attempts=[
            SpineAttempt(
                status=SpineCallStatus.OK, http_status=200, duration_ms=2
            )
        ],
    )
    await bundle.service.enqueue(entry)

    result = await bundle.service.process_due()

    assert result.sent == 1
    accepted_links = await bundle.link_repo.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, accepted.id
    )
    assert [link for link in accepted_links if link.is_active][0].payload_hash == (
        "a" * 64
    )
    # Отклонённый не попал в реестр: следующий проход К1 отправит его снова.
    rejected_links = await bundle.link_repo.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, rejected.id
    )
    assert rejected_links == []

