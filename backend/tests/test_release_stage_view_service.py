"""Тесты ReleaseStageViewService (шаг 5.3, тесты 28–29, 45)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from backend.src.domain.entities.external_id_link import ExternalIdLink
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.services.release_stage_view_service import (
    ReleaseStageViewService,
)
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    IncrementStatus,
    PresentationOutcomeStatus,
    SpineContract,
)
from backend.src.domain.value_objects.spine import link_idempotency_key
from backend.tests.spine_test_utils import (
    SodMock,
    make_pull_bundle,
    seed_backlog_item,
    seed_project,
    seed_stage,
)


def _service(bundle) -> ReleaseStageViewService:
    return ReleaseStageViewService(
        stage_repo=bundle.stage_repo,
        milestone_repo=bundle.milestone_repo,
        backlog_repo=bundle.backlog_repo,
        progress_repo=bundle.progress_repo,
        outcome_repo=bundle.outcome_repo,
        decision_repo=bundle.decision_repo,
        rfi_link_repo=bundle.rfi_link_repo,
        link_repo=bundle.link_repo,
        task_repo=bundle.task_repo,
    )


async def _link_item(bundle, item, external_id: str) -> None:
    await bundle.link_repo.save(
        ExternalIdLink(
            object_type=ExternalIdObjectType.BACKLOG_ITEM,
            object_id=item.id,
            source=ExternalIdSource.SOD,
            external_id=external_id,
            payload_version="k1-backlog-v1",
            idempotency_key=link_idempotency_key(
                ExternalIdSource.SOD, external_id, "k1-backlog-v1"
            ),
        )
    )


async def _k3(bundle, stage, *, external_id, status, refs, changed_at, version):
    await bundle.progress_repo.add_if_absent(
        StageProgress(
            release_stage_id=stage.id,
            contract=SpineContract.K3,
            external_id=external_id,
            increment_status=status,
            status_changed_at=changed_at,
            backlog_item_external_ids=refs,
            payload_version=version,
            received_at=datetime.now(UTC),
        )
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_overview_merges_latest_and_links_elements(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    await _link_item(bundle, item, "BI-1")

    await _k3(
        bundle,
        stage,
        external_id="INC-1",
        status=IncrementStatus.ACCEPTED,
        refs=["BI-1"],
        changed_at=datetime(2026, 5, 1, tzinfo=UTC),
        version="k3-sets-v1.aaaa",
    )
    await bundle.progress_repo.add_if_absent(
        StageProgress(
            release_stage_id=stage.id,
            contract=SpineContract.K4,
            external_id="stage-ext-1",
            norm_hours_total=200,
            payload_version="k4-speed-v1.bbbb",
            received_at=datetime.now(UTC),
        )
    )
    await bundle.outcome_repo.add_if_absent(
        PresentationOutcome(
            release_stage_id=stage.id,
            external_id="PR-1",
            increment_external_id="INC-1",
            outcome=PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS,
            presented_at=datetime(2026, 5, 5, tzinfo=UTC),
            remarks=[
                {"external_id": "RM-1", "severity": "minor"},
                {"external_id": "RM-2", "severity": "major"},
            ],
            backlog_item_external_ids=["BI-1"],
            payload_version="k5-presentations-v1.cccc",
            received_at=datetime.now(UTC),
        )
    )

    overview = await _service(bundle).build_overview(stage.id)

    assert overview.stage.id == stage.id
    assert len(overview.items) == 1
    row = overview.items[0]
    assert row.external_id == "BI-1"
    assert row.increment_status is IncrementStatus.ACCEPTED
    assert row.increment_external_id == "INC-1"
    assert row.outcome is PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS
    assert row.remarks_count == 2
    assert overview.latest_k4 is not None
    assert len(overview.progress) == 2  # по последнему снимку на контракт
    assert overview.diagnostics == []


@pytest.mark.asyncio(loop_scope="function")
async def test_overview_without_k3_gives_diagnostics(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    await _link_item(bundle, item, "BI-1")

    overview = await _service(bundle).build_overview(stage.id)

    assert overview.items[0].increment_status is None
    assert any("снимок К3 не принят" in d for d in overview.diagnostics)


@pytest.mark.asyncio(loop_scope="function")
async def test_overview_worst_status_for_multiple_increments(spine_session):
    """Элемент в двух комплектах: равенство времени → «худший» статус."""
    bundle = make_pull_bundle(spine_session, SodMock())
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    await _link_item(bundle, item, "BI-1")
    same_moment = datetime(2026, 5, 1, 12, tzinfo=UTC)

    await _k3(
        bundle,
        stage,
        external_id="INC-1",
        status=IncrementStatus.ACCEPTED,
        refs=["BI-1"],
        changed_at=same_moment,
        version="k3-sets-v1.aaaa",
    )
    await _k3(
        bundle,
        stage,
        external_id="INC-2",
        status=IncrementStatus.REJECTED,
        refs=["BI-1"],
        changed_at=same_moment,
        version="k3-sets-v1.bbbb",
    )
    await bundle.outcome_repo.add_if_absent(
        PresentationOutcome(
            release_stage_id=stage.id,
            external_id="PR-old",
            increment_external_id="INC-1",
            outcome=PresentationOutcomeStatus.ACCEPTED,
            presented_at=datetime(2026, 5, 1, tzinfo=UTC),
            backlog_item_external_ids=["BI-1"],
            payload_version="k5-presentations-v1.old",
            received_at=datetime.now(UTC),
        )
    )
    await bundle.outcome_repo.add_if_absent(
        PresentationOutcome(
            release_stage_id=stage.id,
            external_id="PR-new",
            increment_external_id="INC-2",
            outcome=PresentationOutcomeStatus.REJECTED,
            presented_at=datetime(2026, 6, 1, tzinfo=UTC),
            backlog_item_external_ids=["BI-1"],
            payload_version="k5-presentations-v1.new",
            received_at=datetime.now(UTC),
        )
    )

    overview = await _service(bundle).build_overview(stage.id)

    row = overview.items[0]
    assert row.increment_status is IncrementStatus.REJECTED  # худший
    assert row.increment_external_id == "INC-2"
    assert row.outcome is PresentationOutcomeStatus.REJECTED
    assert row.outcome_external_id == "PR-new"


@pytest.mark.asyncio(loop_scope="function")
async def test_overview_unknown_external_id_in_diagnostics(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    await seed_backlog_item(bundle.session, project.id, stage.id)

    await _k3(
        bundle,
        stage,
        external_id="INC-1",
        status=IncrementStatus.READY,
        refs=["BI-missing"],
        changed_at=datetime(2026, 5, 1, tzinfo=UTC),
        version="k3-sets-v1.aaaa",
    )

    overview = await _service(bundle).build_overview(stage.id)

    assert overview.items[0].increment_status is None
    assert any(
        "BI-missing" in d and "не найден" in d
        for d in overview.diagnostics
    )
