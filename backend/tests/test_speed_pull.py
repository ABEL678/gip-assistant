"""Service-тесты pull К4 (скорость и прогноз, шаг 5.3, тесты 11–15)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.value_objects.enums import SpineContract
from backend.src.domain.value_objects.spine_pull import PULL_STATUS_REJECTED
from backend.tests.spine_test_utils import (
    SodMock,
    k3_body,
    k4_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)


async def _setup(bundle, *, external_id: str = "stage-ext-1"):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id=external_id
    )
    return project, stage


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_creates_snapshot(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/speed/"] = k4_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == "ok"
    assert result.accepted == 1
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K4
    )
    snapshot = rows[0]
    assert snapshot.external_id == "stage-ext-1"
    assert snapshot.norm_hours_accepted == Decimal("120.50")
    assert snapshot.norm_hours_total == Decimal("200.00")
    assert snapshot.plan_deviation_norm_hours == Decimal("-10.00")
    assert snapshot.plan_deviation_days == -2
    assert snapshot.forecast_acceptance_date.isoformat() == "2026-07-15"
    assert snapshot.burnup[0]["section_code"] == "АР"
    assert snapshot.burnup[0]["accepted_norm_hours"] == "120.50"
    assert snapshot.increments[0]["external_id"] == "INC-1"


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_duplicate_is_noop(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/speed/"] = k4_body(project.code, "stage-ext-1")

    first = await bundle.sync.pull_k4(stage.id)
    second = await bundle.sync.pull_k4(stage.id)

    assert first.accepted == 1
    assert second.status == "duplicate"
    assert second.accepted == 0
    assert second.duplicates == 1
    rows = await bundle.progress_repo.list_by_stage(stage.id)
    assert len(rows) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_negative_norm_rejected_no_partial(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/speed/"] = k4_body(
        project.code, "stage-ext-1", norm_hours_accepted="-5.00"
    )

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "отрицательное" in result.diagnostics[0]
    rows = await bundle.progress_repo.list_by_stage(stage.id)
    assert rows == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_version_downgrade_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    await bundle.progress_repo.add_if_absent(
        StageProgress(
            release_stage_id=stage.id,
            contract=SpineContract.K4,
            external_id="stage-ext-1",
            payload_version="k4-speed-v2.aaaabbbbcccc",
            norm_hours_total=Decimal("200.00"),
            received_at=datetime.now(UTC),
        )
    )
    sod.bodies["/speed/"] = k4_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k4(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "откат версии" in result.diagnostics[0]
    rows = await bundle.progress_repo.list_by_stage(stage.id)
    assert len(rows) == 1  # чужая (более новая) версия не перезаписана


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_write_failure_on_second_fact_rolls_back():
    """Сбой записи на 2-й позиции: ни одной строки фактов (rollback)."""
    stage_id = None
    async with AsyncSessionLocal() as session:
        try:
            project = await seed_project(session)
            stage = await seed_stage(
                session,
                project.id,
                spine_external_id=f"stage-rollback-{uuid4().hex[:8]}",
            )
            stage_id = stage.id
            sod = SodMock()
            sod.bodies["/increments/"] = k3_body(
                project.code,
                stage.spine_external_id,
                increments=[
                    {
                        "external_id": "INC-1",
                        "status": "accepted",
                        "status_changed_at": "2026-05-01T10:00:00+00:00",
                        "backlog_item_external_ids": ["BI-1"],
                    },
                    {
                        "external_id": "INC-2",
                        "status": "rejected",
                        "status_changed_at": "2026-05-02T10:00:00+00:00",
                        "backlog_item_external_ids": ["BI-2"],
                    },
                ],
            )
            bundle = make_pull_bundle(session, sod)
            original = bundle.progress_repo.add_if_absent
            calls = {"n": 0}

            async def _flaky(entry):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise RuntimeError("db write failed")
                return await original(entry)

            bundle.progress_repo.add_if_absent = _flaky
            with pytest.raises(RuntimeError):
                await bundle.sync.pull_k3(stage.id)
            assert calls["n"] == 2
        finally:
            # get_db_session в проде сделал бы rollback при исключении.
            await session.rollback()

    async with AsyncSessionLocal() as session:
        count = (
            await session.execute(
                text(
                    "SELECT count(*) FROM stage_progress "
                    "WHERE release_stage_id = :id"
                ),
                {"id": stage_id},
            )
        ).scalar_one()
    assert count == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_k4_unknown_stage_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)

    result = await bundle.sync.pull_k4(uuid4())

    assert result.status == PULL_STATUS_REJECTED
    assert "не найден" in result.diagnostics[0]
