"""Service-тесты pull К3 (статусы комплектов, шаг 5.3, тесты 1–10, 46)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from backend.src.adapters.spine.client import SpineClient
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)
from backend.src.domain.value_objects.spine_pull import PULL_STATUS_REJECTED
from backend.tests.spine_test_utils import (
    SodMock,
    k3_body,
    k4_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)


async def _from_sod(
    bundle, contract=SpineContract.K3, *, external_id=None, limit=200
):
    """Свои строки журнала `FROM_SOD`.

    `external_id` — `spine_external_id` **своего** этапа: выборка сужается до
    строк, где этот id есть в `external_ids` (JSONB-вхождение), поэтому окно
    `limit` перестаёт быть границей достоверности — чужие K3-строки dev-базы
    не вытесняют свои даже при их числе >200 (долг N2 аудита изоляции).
    Без ключа (этап не создан) остаётся окно — там его приходится брать
    заведомо шире объёма журнала прогона (см. `_sod_log_ids`).
    """
    logs = await bundle.log_repo.list_recent(
        limit, contract=contract, external_id=external_id
    )
    return [e for e in logs if e.direction is SpineDirection.FROM_SOD]


async def _sod_log_ids(
    bundle, contract=SpineContract.K3, *, external_id=None, limit=200
) -> set:
    """id строк журнала, существовавших до действия теста.

    В dev-базе могут лежать чужие строки `spine_call_log` (живые прогоны),
    поэтому «своё» считаем разницей, а не абсолютным количеством.
    """
    return {
        e.id
        for e in await _from_sod(
            bundle, contract, external_id=external_id, limit=limit
        )
    }


def _new_entries(before_ids: set, after) -> list:
    return [e for e in after if e.id not in before_ids]


async def _setup(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    return project, stage


async def _count_rows(session, stage_id) -> int:
    return (
        await session.execute(
            text(
                "SELECT count(*) FROM stage_progress WHERE release_stage_id = :id"
            ),
            {"id": stage_id},
        )
    ).scalar_one()


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k3_creates_rows_and_log(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")
    before_ids = await _sod_log_ids(bundle, external_id=stage.spine_external_id)

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "ok"
    assert result.accepted == 1
    assert result.contract is SpineContract.K3
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K3
    )
    assert len(rows) == 1
    assert rows[0].external_id == "INC-1"
    assert rows[0].increment_status is IncrementStatus.ACCEPTED
    assert rows[0].source.value == "sod"

    own_logs = _new_entries(
        before_ids,
        await _from_sod(bundle, external_id=stage.spine_external_id),
    )
    assert len(own_logs) == 1
    assert own_logs[0].status is SpineCallStatus.OK


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_repeat_same_version_is_duplicate(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")

    first = await bundle.sync.pull_k3(stage.id)
    second = await bundle.sync.pull_k3(stage.id)

    assert first.status == "ok"
    assert second.status == "duplicate"
    assert second.accepted == 0
    assert second.duplicates == 1
    assert await _count_rows(bundle.session, stage.id) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_new_version_keeps_history_and_latest_wins(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")
    await bundle.sync.pull_k3(stage.id)

    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-1",
                "status": "rejected",
                "status_changed_at": "2026-06-02T09:00:00+00:00",
                "backlog_item_external_ids": ["BI-1"],
            }
        ],
    )
    result = await bundle.sync.pull_k3(stage.id)

    assert result.accepted == 1
    assert result.duplicates == 0
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K3
    )
    assert len(rows) == 2
    latest = await bundle.progress_repo.latest_version(
        stage.id, SpineContract.K3, "INC-1"
    )
    assert latest is not None
    assert latest.startswith("k3-sets-v1.")
    assert latest == rows[-1].payload_version


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_incremental_response_does_not_duplicate_unchanged(
    spine_session,
):
    """Ответ +1 новый факт: старый не дублируется, accepted растёт на 1."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")
    first = await bundle.sync.pull_k3(stage.id)
    assert first.accepted == 1

    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-1",
                "status": "accepted",
                "status_changed_at": "2026-05-01T10:00:00+00:00",
                "backlog_item_external_ids": ["BI-1"],
            },
            {
                "external_id": "INC-2",
                "status": "ready",
                "status_changed_at": "2026-05-02T10:00:00+00:00",
                "backlog_item_external_ids": ["BI-2"],
            },
        ],
    )
    second = await bundle.sync.pull_k3(stage.id)

    assert second.accepted == 1
    assert second.duplicates == 1
    rows = await bundle.progress_repo.list_by_stage(
        stage.id, contract=SpineContract.K3
    )
    assert [row.external_id for row in rows].count("INC-1") == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_unsupported_schema_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code, "stage-ext-1", schema="k3-sets-v9"
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "неизвестная версия схемы" in result.diagnostics[0]
    assert await _count_rows(bundle.session, stage.id) == 0
    logs = await _from_sod(bundle, external_id=stage.spine_external_id)
    assert logs[0].status is SpineCallStatus.FAILED


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_version_downgrade_rejected_without_partial(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    await bundle.progress_repo.add_if_absent(
        StageProgress(
            release_stage_id=stage.id,
            contract=SpineContract.K3,
            external_id="INC-1",
            payload_version="k3-sets-v2.deadbeef0001",
            increment_status=IncrementStatus.ACCEPTED,
            received_at=datetime.now(UTC),
        )
    )
    sod.bodies["/increments/"] = k3_body(project.code, "stage-ext-1")

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "откат версии" in result.diagnostics[0]
    assert await _count_rows(bundle.session, stage.id) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_unknown_stage_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    # Этапа нет, поэтому своего `spine_external_id` для фильтра тоже нет:
    # строку журнала опознаём по разнице id в окне, взятом заведомо шире
    # журнала одного прогона (иначе окно 200 — узкое место, долг N2).
    before_ids = await _sod_log_ids(bundle, limit=5000)

    result = await bundle.sync.pull_k3(uuid4())

    assert result.status == PULL_STATUS_REJECTED
    assert "не найден" in result.diagnostics[0]
    own_logs = _new_entries(before_ids, await _from_sod(bundle, limit=5000))
    assert len(own_logs) == 1
    assert own_logs[0].status is SpineCallStatus.FAILED


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_project_code_mismatch_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body("ANOTHER-PROJECT", "stage-ext-1")

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "другому проекту" in result.diagnostics[0]
    assert await _count_rows(bundle.session, stage.id) == 0


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_non_dict_body_rejected(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    # Пустой ответ СОД (нет тела) — не dict/пусто → отказ.
    bundle.sync._call_service = SpineCallService(
        port=SpineClient(
            base_url="https://sod.test",
            api_token="token",
            scopes=None,
            max_attempts=1,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text="")
            ),
        ),
        log_repo=bundle.log_repo,
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == PULL_STATUS_REJECTED
    assert "пуст" in result.diagnostics[0]
    logs = await _from_sod(bundle, external_id=stage.spine_external_id)
    assert logs[0].status is SpineCallStatus.FAILED


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_all_duplicates_writes_exactly_one_log(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-1",
                "status": "ready",
                "status_changed_at": "2026-05-01T10:00:00+00:00",
                "backlog_item_external_ids": ["BI-1"],
            },
            {
                "external_id": "INC-2",
                "status": "draft",
                "status_changed_at": None,
                "backlog_item_external_ids": [],
            },
        ],
    )
    await bundle.sync.pull_k3(stage.id)
    before = len(await _from_sod(bundle, external_id=stage.spine_external_id))

    result = await bundle.sync.pull_k3(stage.id)

    after = len(await _from_sod(bundle, external_id=stage.spine_external_id))
    assert after - before == 1  # одна строка применения на pull
    assert result.status == "duplicate"
    assert result.duplicates == 2
    assert await _count_rows(bundle.session, stage.id) == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_backlog_refs_stored(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-7",
                "status": "presented",
                "status_changed_at": "2026-05-02T08:30:00+00:00",
                "backlog_item_external_ids": ["BI-1", "BI-2"],
            }
        ],
    )

    await bundle.sync.pull_k3(stage.id)

    rows = await bundle.progress_repo.list_by_stage(stage.id)
    assert rows[0].backlog_item_external_ids == ["BI-1", "BI-2"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k3_valid_decimal_and_dates_accepted(spine_session):
    """Decimal/date в ответе СОД парсятся и принимаются (тест 46)."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-1",
                "status": "accepted",
                "status_changed_at": "2026-05-01",  # date без времени
                "backlog_item_external_ids": ["BI-1"],
            }
        ],
    )
    sod.bodies["/speed/"] = k4_body(project.code, "stage-ext-1")

    k3 = await bundle.sync.pull_k3(stage.id)
    k4 = await bundle.sync.pull_k4(stage.id)

    assert k3.status == "ok"
    assert k4.status == "ok"
    rows = await bundle.progress_repo.list_by_stage(stage.id)
    k3_row = next(r for r in rows if r.contract is SpineContract.K3)
    assert k3_row.status_changed_at is not None
    assert k3_row.status_changed_at.year == 2026
    k4_row = next(r for r in rows if r.contract is SpineContract.K4)
    assert k4_row.norm_hours_accepted == Decimal("120.50")
    assert k4_row.plan_deviation_days == -2
    assert k4_row.forecast_acceptance_date.isoformat() == "2026-07-15"

@pytest.mark.asyncio(loop_scope="function")
async def test_k3_empty_increments_status_duplicate(spine_session):
    """Пустой список фактов — не «ok с нулём», а duplicate."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code, "stage-ext-1", increments=[]
    )

    result = await bundle.sync.pull_k3(stage.id)

    assert result.status == "duplicate"
    assert result.accepted == 0
