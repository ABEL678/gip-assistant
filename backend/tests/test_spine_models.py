"""Интеграционные тесты моделей состава работ и спайна (шаг 5.1/5.3).

Реальная БД, savepoint-изоляция: все данные теста откатываются.
Проверяют persist/маппинг, M:N, enum-значения в БД и GIN на JSONB.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.release_stage_milestone import (
    ReleaseStageMilestoneModel,
)
from backend.src.adapters.db.models.result import ResultModel
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.backlog_item_rfi_link_repo import (
    SqlAlchemyBacklogItemRfiLinkRepository,
)
from backend.src.adapters.db.repositories.presentation_outcome_repo import (
    SqlAlchemyPresentationOutcomeRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.stage_progress_repo import (
    SqlAlchemyStageProgressRepository,
)
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.backlog_item_rfi_link import BacklogItemRfiLink
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    MilestoneType,
    PremiseCategory,
    PresentationOutcomeStatus,
    ReleaseStageStatus,
    SpineCallStatus,
    SpineContract,
    SpineDirection,
    StageType,
)


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed_project(session) -> object:
    project_id = uuid4()
    session.add(
        Project(
            id=project_id,
            name="Spine Test Project",
            code=f"SPINE-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    await session.flush()
    return project_id


async def _seed_stage(
    session,
    project_id,
    *,
    section_codes: list[str] | None = None,
) -> ReleaseStage:
    repo = SqlAlchemyReleaseStageRepository(session)
    return await repo.save(
        ReleaseStage(
            project_id=project_id,
            name="Этап ПД по договору",
            stage=StageType.PD,
            status=ReleaseStageStatus.IN_PROGRESS,
            planned_start_date=date(2026, 1, 15),
            planned_end_date=date(2026, 6, 30),
            section_codes=["АР", "КР"] if section_codes is None else section_codes,
        )
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_release_stage_persist_and_read(session):
    """Элементы этапа: enum-значения в БД values, JSONB section_codes."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)

    repo = SqlAlchemyReleaseStageRepository(session)
    loaded = await repo.get(stage.id)

    assert loaded is not None
    assert loaded.status is ReleaseStageStatus.IN_PROGRESS
    assert loaded.stage is StageType.PD
    assert loaded.section_codes == ["АР", "КР"]
    assert loaded.planned_start_date == date(2026, 1, 15)

    row = (
        await session.execute(
            text("SELECT status, stage FROM release_stages WHERE id = :id"),
            {"id": stage.id},
        )
    ).one()
    assert row[0] == "in_progress"  # value StrEnum, не имя члена
    assert row[1] == "PD"

    by_project = await repo.list_by_project(project_id)
    assert [s.id for s in by_project] == [stage.id]


@pytest.mark.asyncio(loop_scope="function")
async def test_release_stage_result_m2m(session):
    """add_result_link → result_ids; повторный вызов не дублирует."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)

    result_id = uuid4()
    session.add(
        ResultModel(
            id=result_id,
            project_id=project_id,
            formulation="Результат: раздел АР сдан",
        )
    )
    await session.flush()

    repo = SqlAlchemyReleaseStageRepository(session)
    await repo.add_result_link(stage.id, result_id)
    await repo.add_result_link(stage.id, result_id)

    assert await repo.result_ids(stage.id) == [result_id]

    loaded = await repo.get(stage.id)
    assert loaded is not None
    assert loaded.result_ids == [result_id]


@pytest.mark.asyncio(loop_scope="function")
async def test_release_stage_milestone_persist(session):
    """N:1 к этапу, milestone_type, planned_date/actual_date (факт)."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)

    milestone_id = uuid4()
    session.add(
        ReleaseStageMilestoneModel(
            id=milestone_id,
            release_stage_id=stage.id,
            formulation="Приёмка раздела АР заказчиком",
            milestone_type=MilestoneType.ACCEPTANCE,
            planned_date=date(2026, 5, 20),
        )
    )
    await session.flush()

    row = (
        await session.execute(
            text(
                "SELECT milestone_type, planned_date, actual_date "
                "FROM release_stage_milestones WHERE id = :id"
            ),
            {"id": milestone_id},
        )
    ).one()
    assert row[0] == "acceptance"
    assert row[1] == date(2026, 5, 20)
    assert row[2] is None  # веха не наступила

    session.add(
        ReleaseStageMilestoneModel(
            id=uuid4(),
            release_stage_id=stage.id,
            formulation="Экспертиза ПД",
            milestone_type=MilestoneType.EXPERTISE,
            planned_date=date(2026, 6, 1),
            actual_date=date(2026, 6, 5),
        )
    )
    await session.flush()
    count = (
        await session.execute(
            text(
                "SELECT count(*) FROM release_stage_milestones "
                "WHERE release_stage_id = :id"
            ),
            {"id": stage.id},
        )
    ).scalar_one()
    assert count == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_backlog_item_persist(session):
    """Numeric-оценка, приоритет, порядок, state, section_code."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)

    repo = SqlAlchemyBacklogItemRepository(session)
    saved = await repo.save(
        BacklogItem(
            project_id=project_id,
            release_stage_id=stage.id,
            formulation="Разработать раздел АР: планы и разрезы",
            estimate_norm_hours=Decimal("120.50"),
            priority=3,
            order_index=2,
            state=BacklogItemState.READY,
            section_code="АР",
        )
    )

    loaded = await repo.get(saved.id)
    assert loaded is not None
    assert loaded.estimate_norm_hours == Decimal("120.50")
    assert loaded.priority == 3
    assert loaded.order_index == 2
    assert loaded.state is BacklogItemState.READY
    assert loaded.section_code == "АР"
    assert loaded.source_decision_id is None

    row = (
        await session.execute(
            text("SELECT state, estimate_norm_hours FROM backlog_items WHERE id = :id"),
            {"id": saved.id},
        )
    ).one()
    assert row[0] == "ready"
    assert row[1] == Decimal("120.50")

    by_stage = await repo.list_by_stage(stage.id)
    assert [i.id for i in by_stage] == [saved.id]


@pytest.mark.asyncio(loop_scope="function")
async def test_backlog_item_premises_m2m(session):
    """Связь «вводная → элемент» сохраняется, читается и пересинхронизируется."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)

    premise_ids = [uuid4(), uuid4()]
    for premise_id in premise_ids:
        session.add(
            PremiseModel(
                id=premise_id,
                project_id=project_id,
                category=PremiseCategory.SOURCE_DATA,
                name=f"ИД {premise_id.hex[:6]}",
            )
        )
    await session.flush()

    repo = SqlAlchemyBacklogItemRepository(session)
    saved = await repo.save(
        BacklogItem(
            project_id=project_id,
            release_stage_id=stage.id,
            formulation="Выполнить раздел КР по исходным данным",
            estimate_norm_hours=Decimal("80"),
            priority=2,
            section_code="КР",
            premise_ids=premise_ids,
        )
    )

    assert set(await repo.premise_ids(saved.id)) == set(premise_ids)

    # UPDATE: delete + insert — остаётся только одна связь.
    saved.premise_ids = [premise_ids[1]]
    await repo.save(saved)
    assert await repo.premise_ids(saved.id) == [premise_ids[1]]


@pytest.mark.asyncio(loop_scope="function")
async def test_spine_call_log_jsonb_gin(session):
    """external_ids пишется в JSONB, выборка по содержанию и GIN-индекс."""
    repo = SqlAlchemySpineCallLogRepository(session)
    # Свои уникальные ключи: чужие строки журнала в dev-базе не влияют.
    suffix = uuid4().hex[:8]
    ext_id_1 = f"SOD-BI-0001-{suffix}"
    ext_id_2 = f"SOD-BI-0002-{suffix}"
    saved = await repo.save(
        SpineCallLog(
            contract=SpineContract.K1,
            direction=SpineDirection.TO_SOD,
            status=SpineCallStatus.OK,
            external_ids=[ext_id_1, ext_id_2],
            duration_ms=42,
            payload_version="k1.v1",
            http_status=200,
            request_id=f"req-{suffix}",
        )
    )

    loaded = await repo.list_recent(limit=10, external_id=ext_id_1)
    assert [e.id for e in loaded] == [saved.id]
    assert loaded[0].external_ids == [ext_id_1, ext_id_2]
    assert loaded[0].contract is SpineContract.K1

    found = (
        await session.execute(
            text(
                "SELECT count(*) FROM spine_call_log "
                "WHERE external_ids @> CAST(:ids AS jsonb)"
            ),
            {"ids": f'["{ext_id_1}"]'},
        )
    ).scalar_one()
    assert found == 1

    indexdef = (
        await session.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE indexname = 'idx_spine_call_log_external_ids'"
            )
        )
    ).scalar_one()
    assert "gin" in indexdef.lower()


# ---------- Шаг 5.3: модели приёма К3/К4/К5 ----------


@pytest.mark.asyncio(loop_scope="function")
async def test_stage_progress_persist_roundtrip(session):
    """stage_progress: enum/JSONB/Numeric/даты и ключ идемпотентности."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    repo = SqlAlchemyStageProgressRepository(session)

    entry = StageProgress(
        release_stage_id=stage.id,
        contract=SpineContract.K4,
        external_id="stage-ext-1",
        norm_hours_accepted=Decimal("120.50"),
        norm_hours_total=Decimal("200.00"),
        burnup=[
            {
                "section_code": "АР",
                "accepted_norm_hours": "120.50",
                "total_norm_hours": "200.00",
            }
        ],
        increments=[{"external_id": "INC-1", "norm_hours_accepted": "120.50"}],
        backlog_item_external_ids=["BI-1"],
        forecast_acceptance_date=date(2026, 7, 15),
        forecast_generated_at=datetime(2026, 6, 1, tzinfo=UTC),
        plan_deviation_norm_hours=Decimal("-10.00"),
        plan_deviation_days=-2,
        payload_version="k4-speed-v1.abc123abc123",
        payload_hash="deadbeef",
        raw={"schema_version": "k4-speed-v1"},
        received_at=datetime.now(UTC),
    )
    assert await repo.add_if_absent(entry) is True
    assert await repo.add_if_absent(entry) is False  # повтор по ключу

    rows = await repo.list_by_stage(stage.id)
    assert len(rows) == 1
    loaded = rows[0]
    assert loaded.norm_hours_accepted == Decimal("120.50")
    assert loaded.burnup[0]["section_code"] == "АР"
    assert loaded.forecast_acceptance_date == date(2026, 7, 15)
    assert loaded.plan_deviation_days == -2
    assert await repo.exists(
        SpineContract.K4,
        loaded.source,
        "stage-ext-1",
        "k4-speed-v1.abc123abc123",
    )
    assert await repo.latest_version(
        stage.id, SpineContract.K4, "stage-ext-1"
    ) == "k4-speed-v1.abc123abc123"

    row = (
        await session.execute(
            text(
                "SELECT contract, source FROM stage_progress WHERE id = :id"
            ),
            {"id": loaded.id},
        )
    ).one()
    assert row[0] == "K4"
    assert row[1] == "sod"


@pytest.mark.asyncio(loop_scope="function")
async def test_presentation_outcome_persist_roundtrip(session):
    """presentation_outcomes: исход-энум, замечания и remark_actions JSONB."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    repo = SqlAlchemyPresentationOutcomeRepository(session)

    entry = PresentationOutcome(
        release_stage_id=stage.id,
        external_id="PR-1",
        increment_external_id="INC-1",
        outcome=PresentationOutcomeStatus.REJECTED,
        presented_at=datetime(2026, 5, 5, tzinfo=UTC),
        remarks=[
            {
                "external_id": "RM-1",
                "formulation": "Не соответствует ТЗ",
                "severity": "blocking",
            }
        ],
        backlog_item_external_ids=["BI-1"],
        remark_actions=[
            {
                "kind": "decision",
                "source_key": "presentation:PR-1",
                "remark_external_id": None,
                "object_id": str(uuid4()),
                "created_at": datetime.now(UTC).isoformat(),
            }
        ],
        payload_version="k5-presentations-v1.abc123abc123",
        raw={"schema_version": "k5-presentations-v1"},
        received_at=datetime.now(UTC),
    )
    assert await repo.add_if_absent(entry) is True
    assert await repo.add_if_absent(entry) is False

    rows = await repo.list_by_stage(stage.id)
    assert len(rows) == 1
    assert rows[0].outcome is PresentationOutcomeStatus.REJECTED
    assert rows[0].remarks[0]["severity"] == "blocking"
    assert rows[0].remark_actions[0]["kind"] == "decision"
    assert await repo.exists(
        rows[0].source, "PR-1", "k5-presentations-v1.abc123abc123"
    )

    raw_outcome = (
        await session.execute(
            text(
                "SELECT outcome FROM presentation_outcomes WHERE id = :id"
            ),
            {"id": rows[0].id},
        )
    ).scalar_one()
    assert raw_outcome == "rejected"


@pytest.mark.asyncio(loop_scope="function")
async def test_backlog_item_rfi_link_persist_roundtrip(session):
    """backlog_item_rfi_links: пара уникальна, поля SLA сохраняются."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    item_repo = SqlAlchemyBacklogItemRepository(session)
    item = await item_repo.save(
        BacklogItem(
            project_id=project_id,
            release_stage_id=stage.id,
            formulation="Разработать раздел АР",
            estimate_norm_hours=Decimal("50.00"),
            priority=2,
            section_code="АР",
        )
    )
    task = await SqlAlchemyTaskRepository(session).save(
        Task(project_id=project_id, title="RFI: уточнить ИД")
    )
    repo = SqlAlchemyBacklogItemRfiLinkRepository(session)

    saved = await repo.save(
        BacklogItemRfiLink(
            backlog_item_id=item.id,
            rfi_task_id=task.id,
            sla_type="delivery",
            affects_forecast=False,
            impact_days=7,
        )
    )

    loaded = await repo.get(saved.id)
    assert loaded is not None
    assert loaded.sla_type == "delivery"
    assert loaded.affects_forecast is False
    assert loaded.impact_days == 7
    assert (await repo.get_by_pair(item.id, task.id)).id == saved.id
    assert [row.id for row in await repo.list_by_stage(stage.id)] == [saved.id]

    with pytest.raises(IntegrityError):
        # UNIQUE-пара на уровне БД; SAVEPOINT откатывает только вставку.
        async with session.begin_nested():
            await repo.save(
                BacklogItemRfiLink(
                    backlog_item_id=item.id,
                    rfi_task_id=task.id,
                )
            )
