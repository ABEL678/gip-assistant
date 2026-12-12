"""Тесты SpineSyncService: К1/К2 и К1 вверх (5.2, тесты 15–22a)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.task import Task
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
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
from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpineResponse,
    SpineUnavailableError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.services.spine_sync_service import SpineSyncService
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    SpineCallStatus,
    SpineContract,
    SpineOutboxStatus,
    UserRole,
)
from backend.src.domain.value_objects.spine import (
    ExternalStructure,
    ExternalStructureMapping,
    GoalCandidate,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    ok_response,
    seed_backlog_item,
    seed_milestone,
    seed_project,
    seed_stage,
    seed_user,
)


class _SyncBundle:
    def __init__(self, session):
        self.session = session
        self.port = FakeSpinePort()
        self.stage = SqlAlchemyReleaseStageRepository(session)
        self.milestone = SqlAlchemyReleaseStageMilestoneRepository(session)
        self.project = SqlAlchemyProjectRepository(session)
        self.backlog = SqlAlchemyBacklogItemRepository(session)
        self.link = SqlAlchemyExternalIdLinkRepository(session)
        self.log = SqlAlchemySpineCallLogRepository(session)
        self.user = SqlAlchemyUserRepository(session)
        self.outbox_repo = SqlAlchemySpineOutboxRepository(session)
        self.decision = SqlAlchemyManagementDecisionRepository(session)
        self.plan = SqlAlchemyImplementationPlanRepository(session)
        self.call = SpineCallService(port=self.port, log_repo=self.log)
        self.outbox = SpineOutboxService(
            outbox_repo=self.outbox_repo,
            link_repo=self.link,
            decision_repo=self.decision,
            plan_repo=self.plan,
            call_service=self.call,
        )
        self.sync = SpineSyncService(
            stage_repo=self.stage,
            milestone_repo=self.milestone,
            project_repo=self.project,
            backlog_repo=self.backlog,
            link_repo=self.link,
            log_repo=self.log,
            user_repo=self.user,
            call_service=self.call,
            outbox_service=self.outbox,
            resolver=SqlAlchemyExternalStructureResolver(session),
            project_structures_path="/projects/{project_code}/structures/",
        )


@pytest.fixture
def bundle(spine_session):
    return _SyncBundle(spine_session)


async def _seed_stage_and_item(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    return project, stage, item


@pytest.mark.asyncio(loop_scope="function")
async def test_push_backlog_items_creates_external_ids(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)

    result = await bundle.sync.push_backlog_items(stage.id, mode="all")

    assert result.status == SpineCallStatus.OK
    assert bundle.port.calls, "вызов не ушёл"
    payload = bundle.port.calls[0].payload
    external_id = payload["items"][0]["external_id"]
    assert external_id.startswith("gip-backlog-")
    assert str(item.id) not in json.dumps(payload, ensure_ascii=False)
    link = await bundle.link.get_or_none(
        ExternalIdSource.ASSISTANT, external_id
    )
    assert link is not None and link.payload_hash

    # external_id > 200 символов — ValueError (не усечение).
    async def _long_external_id(item):
        return "X" * 201, ExternalIdSource.SOD

    bundle.sync._external_id_for_item = _long_external_id  # type: ignore[method-assign]
    with pytest.raises(ValueError):
        await bundle.sync.push_backlog_items(stage.id, mode="all")


@pytest.mark.asyncio(loop_scope="function")
async def test_first_push_failed_then_retry_goes_to_network(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)
    bundle.port.raise_for["K1"] = SpineUnavailableError("down")

    first = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert first.outbox_id is not None
    link = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, item.id
    )
    assert link and link[0].payload_hash is None

    bundle.port.raise_for.clear()
    second = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert second.status == SpineCallStatus.OK
    assert len(bundle.port.calls) == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_k1_first_creates_stage_external_id(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)
    await bundle.sync.push_backlog_items(stage.id, mode="all")
    fresh = await bundle.stage.get(stage.id)
    assert fresh.spine_external_id.startswith("gip-stage-")
    first_id = fresh.spine_external_id

    await bundle.sync.push_release_stage_calendar(stage.id)
    fresh = await bundle.stage.get(stage.id)
    assert fresh.spine_external_id == first_id


@pytest.mark.asyncio(loop_scope="function")
async def test_push_backlog_items_repeat_no_duplicates(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)
    await bundle.sync.push_backlog_items(stage.id, mode="all")
    calls_after_first = len(bundle.port.calls)
    second = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert second.status == SpineCallStatus.SKIPPED
    assert len(bundle.port.calls) == calls_after_first
    links = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, item.id
    )
    assert len([link for link in links if link.is_active]) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_push_backlog_items_order_change_new_key(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)
    await bundle.sync.push_backlog_items(stage.id, mode="all")
    first_key = bundle.port.calls[0].call_key

    item.order_index = 5
    await bundle.backlog.save(item)
    await bundle.sync.push_backlog_items(stage.id, mode="all")

    assert len(bundle.port.calls) == 2
    assert bundle.port.calls[1].call_key != first_key
    links = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, item.id
    )
    active = [link for link in links if link.is_active]
    assert len(active) == 1
    assert active[0].payload_version.startswith("k1-backlog-v1.")


@pytest.mark.asyncio(loop_scope="function")
async def test_push_mid_list_failure_rolls_back_links(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    item1 = await seed_backlog_item(bundle.session, project.id, stage.id)
    item2 = await seed_backlog_item(
        bundle.session, project.id, stage.id, formulation="Второй элемент"
    )

    original = bundle.link.supersede
    counter = {"n": 0}

    async def flaky(link):
        counter["n"] += 1
        if counter["n"] == 2:
            raise ExternalIdLinkConflictError("boom")
        return await original(link)

    bundle.link.supersede = flaky  # type: ignore[method-assign]
    with pytest.raises(ExternalIdLinkConflictError):
        async with bundle.session.begin_nested():
            await bundle.sync.push_backlog_items(stage.id, mode="all")
            raise AssertionError("unreachable")

    # Supersede первого элемента откатился вместе с savepoint.
    for item in (item1, item2):
        links = await bundle.link.list_by_object(
            ExternalIdObjectType.BACKLOG_ITEM, item.id
        )
        assert all(link.payload_hash is None for link in links)


@pytest.mark.asyncio(loop_scope="function")
async def test_push_failure_enqueues_outbox(bundle):
    project, stage, item = await _seed_stage_and_item(bundle)
    bundle.port.raise_for["K1"] = SpineUnavailableError("down")
    result = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert result.outbox_id is not None
    entry = await bundle.outbox_repo.get_by_call_key(result.call_key)
    assert entry is not None
    assert entry.status == SpineOutboxStatus.PENDING


@pytest.mark.asyncio(loop_scope="function")
async def test_push_calendar_goal_candidate_requires_gip(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    designer = await seed_user(bundle.session, UserRole.OBSERVER)

    with pytest.raises(ValueError):
        await bundle.sync.push_release_stage_calendar(
            stage.id,
            goal_candidate=GoalCandidate(
                formulation="Цель цикла по этапу ПД",
                approved_by=designer.id,
                approved_at=datetime.now(UTC),
            ),
        )
    with pytest.raises(ValueError):
        await bundle.sync.push_release_stage_calendar(
            stage.id, goal_candidate=GoalCandidate(formulation="Без ГИПа")
        )
    assert not bundle.port.calls


@pytest.mark.asyncio(loop_scope="function")
async def test_push_calendar_approved_goes_down(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    gip = await seed_user(bundle.session, UserRole.GIP)

    result = await bundle.sync.push_release_stage_calendar(
        stage.id,
        goal_candidate=GoalCandidate(
            formulation="Цель цикла по этапу ПД",
            approved_by=gip.id,
            approved_at=datetime.now(UTC),
        ),
    )
    assert result.status == SpineCallStatus.OK
    payload = bundle.port.calls[0].payload
    assert payload["goal_candidate"]["approved_by_gip"] is True
    serialized = json.dumps(payload, ensure_ascii=False)
    assert str(gip.id) not in serialized
    assert str(stage.id) not in serialized


@pytest.mark.asyncio(loop_scope="function")
async def test_push_calendar_unchanged_skipped(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    await bundle.sync.push_release_stage_calendar(stage.id)
    calls = len(bundle.port.calls)
    second = await bundle.sync.push_release_stage_calendar(stage.id)
    assert second.status == SpineCallStatus.SKIPPED
    assert len(bundle.port.calls) == calls


@pytest.mark.asyncio(loop_scope="function")
async def test_call_log_keeps_stage_external_id_for_last_ok(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    await bundle.sync.push_release_stage_calendar(stage.id)
    fresh = await bundle.stage.get(stage.id)
    entries = await bundle.log.list_recent(external_id=fresh.spine_external_id)
    assert entries
    last = await bundle.log.last_ok(SpineContract.K2, fresh.spine_external_id)
    assert last is not None


@pytest.mark.asyncio(loop_scope="function")
async def test_register_k1_base_structures_idempotent(bundle):
    project = await seed_project(bundle.session)
    task = Task(
        id=uuid4(),
        project_id=project.id,
        title="Задание СОД",
        section_code="АР",
    )
    bundle.session.add(task)
    await bundle.session.flush()

    structures = [
        ExternalStructure(
            external_id="SOD-TASK-1",
            object_type=ExternalIdObjectType.TASK,
            payload_version="k1-base-v1",
            payload_hash="hash-1",
        )
    ]
    mapping = ExternalStructureMapping(
        external_id="SOD-TASK-1",
        object_type=ExternalIdObjectType.TASK,
        object_id=task.id,
    )
    first = await bundle.sync.ingest_k1_base_structures(
        project.code, structures, [mapping]
    )
    second = await bundle.sync.ingest_k1_base_structures(
        project.code, structures, [mapping]
    )
    assert first.registered == ["SOD-TASK-1"]
    assert second.registered == ["SOD-TASK-1"]
    links = await bundle.link.list_by_object(
        ExternalIdObjectType.TASK, task.id
    )
    active = [link for link in links if link.is_active]
    assert len(active) == 1

    unsupported = await bundle.sync.ingest_k1_base_structures(
        project.code,
        [
            ExternalStructure(
                external_id="SOD-DEL-1",
                object_type=ExternalIdObjectType.DELIVERABLE,
                payload_version="k1-base-v1",
            )
        ],
        [
            ExternalStructureMapping(
                external_id="SOD-DEL-1",
                object_type=ExternalIdObjectType.DELIVERABLE,
                object_id=uuid4(),
            )
        ],
    )
    assert unsupported.unsupported == ["SOD-DEL-1"]


@pytest.mark.asyncio(loop_scope="function")
async def test_calendar_same_milestone_text_distinct_ids(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    await seed_milestone(bundle.session, stage.id)
    await seed_milestone(bundle.session, stage.id)
    await bundle.sync.push_release_stage_calendar(stage.id)
    milestones = bundle.port.calls[0].payload["milestones"]
    ids = [m["external_id"] for m in milestones]
    assert len(ids) == 2
    assert len(set(ids)) == 2
    assert all(i.startswith("gip-ms-") for i in ids)


@pytest.mark.asyncio(loop_scope="function")
async def test_k2_outbox_delivery_logged_and_next_push_skipped(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    bundle.port.raise_for["K2"] = SpineUnavailableError("down")
    queued = await bundle.sync.push_release_stage_calendar(stage.id)
    assert queued.outbox_id is not None

    bundle.port.raise_for.clear()
    bundle.port.responses["K2"] = ok_response()
    processed = await bundle.outbox.process_due()
    assert processed.sent == 1

    bundle.port.responses.clear()
    again = await bundle.sync.push_release_stage_calendar(stage.id)
    assert again.status == SpineCallStatus.SKIPPED


@pytest.mark.asyncio(loop_scope="function")
async def test_k2_new_push_supersedes_stale_pending(bundle):
    """Успешный K2 гасит прежнюю pending-рамку (не доставляется позже)."""
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)

    bundle.port.raise_for["K2"] = SpineUnavailableError("down")
    v1 = await bundle.sync.push_release_stage_calendar(stage.id)
    assert v1.outbox_id is not None

    bundle.port.raise_for.clear()
    bundle.port.responses["K2"] = ok_response()
    fresh = await bundle.stage.get(stage.id)
    fresh.name = "Этап ПД (изменённый)"
    await bundle.stage.save(fresh)
    v2 = await bundle.sync.push_release_stage_calendar(stage.id)
    assert v2.status == SpineCallStatus.OK

    entry = await bundle.outbox_repo.get_by_call_key(v1.call_key)
    assert entry.status == SpineOutboxStatus.DEAD

    bundle.port.responses.clear()
    processed = await bundle.outbox.process_due()
    assert processed.sent == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_outbox_delivery_keeps_sod_source(bundle):
    """K1 fail → outbox → delivery: source=sod сохраняется в реестре."""
    project, stage, item = await _seed_stage_and_item(bundle)
    await bundle.link.save(
        ExternalIdLink(
            object_type=ExternalIdObjectType.BACKLOG_ITEM,
            object_id=item.id,
            source=ExternalIdSource.SOD,
            external_id="SOD-BI-1",
            payload_version="k1-backlog-v1",
            idempotency_key="lnk:sod-bi-1",
        )
    )

    bundle.port.raise_for["K1"] = SpineUnavailableError("down")
    queued = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert queued.outbox_id is not None

    bundle.port.raise_for.clear()
    bundle.port.responses["K1"] = ok_response()
    await bundle.outbox.process_due()

    links = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, item.id
    )
    active = [link for link in links if link.is_active]
    assert len(active) == 1
    assert active[0].source == ExternalIdSource.SOD
    assert active[0].external_id == "SOD-BI-1"


# ----------------------------------------------------------------------
# Аудит К1 (B1): отклонённые СОД элементы не считаются доставленными
# ----------------------------------------------------------------------


def _partial_response(rejected: list[dict]) -> SpineResponse:
    """Ответ приёмника `200 partial` с непустым `rejected[]` (§7.3)."""
    return SpineResponse(
        final_status=SpineCallStatus.OK,
        http_status=200,
        body={"status": "partial", "accepted": 1, "rejected": rejected},
        error=None,
        attempts=[
            SpineAttempt(
                status=SpineCallStatus.OK, http_status=200, duration_ms=2
            )
        ],
    )


async def _two_items_with_fixed_ids(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    accepted = await seed_backlog_item(
        bundle.session, project.id, stage.id, formulation="Принятый элемент"
    )
    rejected = await seed_backlog_item(
        bundle.session, project.id, stage.id, formulation="Отклонённый элемент"
    )
    ids = {
        accepted.id: "gip-backlog-acc00001",
        rejected.id: "gip-backlog-rej00001",
    }

    async def _fixed_id(item):
        return ids[item.id], ExternalIdSource.ASSISTANT

    bundle.sync._external_id_for_item = _fixed_id  # type: ignore[method-assign]
    response = _partial_response(
        [
            {
                "index": 1,
                "external_id": ids[rejected.id],
                "reason": "unknown_section_code",
                "detail": {"section_code": "АР"},
            }
        ]
    )
    bundle.port.responses["K1"] = response
    return stage, accepted, rejected, ids


@pytest.mark.asyncio(loop_scope="function")
async def test_rejected_element_is_resent_on_next_push(bundle):
    """Отклонённый элемент уходит снова, принятый — нет (B1 + идемпотентность)."""
    stage, accepted, rejected, ids = await _two_items_with_fixed_ids(bundle)

    first = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert first.status == SpineCallStatus.OK
    assert [record.external_id for record in first.rejected] == [
        ids[rejected.id]
    ]
    assert first.items_sent == 2

    # Принятый элемент получил хеш — повторно не пойдёт.
    accepted_links = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, accepted.id
    )
    assert [link for link in accepted_links if link.is_active][0].payload_hash

    # Отклонённый — без хеша: он не доставлен, а не «доставлен и забыт».
    rejected_links = await bundle.link.list_by_object(
        ExternalIdObjectType.BACKLOG_ITEM, rejected.id
    )
    assert all(link.payload_hash is None for link in rejected_links)

    # Второй прогон: отклонённый ОТПРАВЛЯЕТСЯ СНОВА, принятый не шлётся.
    second = await bundle.sync.push_backlog_items(stage.id, mode="all")
    assert second.status == SpineCallStatus.OK
    assert len(bundle.port.calls) == 2
    resent = [item["external_id"] for item in bundle.port.calls[-1].payload["items"]]
    assert resent == [ids[rejected.id]]


@pytest.mark.asyncio(loop_scope="function")
async def test_rejected_reason_is_visible_with_fix_hint(bundle):
    """Человеку видно: какой элемент, причина СОД и чем чинится (B1)."""
    stage, _accepted, rejected, ids = await _two_items_with_fixed_ids(bundle)

    result = await bundle.sync.push_backlog_items(stage.id, mode="all")

    assert any(
        ids[rejected.id] in text and "unknown_section_code" in text
        for text in result.diagnostics
    ), result.diagnostics
    assert any("К0-a" in text for text in result.diagnostics), result.diagnostics


@pytest.mark.asyncio(loop_scope="function")
async def test_long_formulation_warns_about_receiver_limit(bundle):
    """Формулировка 501–1000 символов: предупреждение, а не тихий отказ (B2)."""
    project = await seed_project(bundle.session)
    stage = await seed_stage(bundle.session, project.id)
    await seed_backlog_item(
        bundle.session, project.id, stage.id, formulation="Д" * 700
    )

    result = await bundle.sync.push_backlog_items(stage.id, mode="all")

    assert result.status == SpineCallStatus.OK
    assert any(
        "500" in text and "1000" in text for text in result.diagnostics
    ), result.diagnostics

