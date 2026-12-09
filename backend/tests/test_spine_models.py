"""Интеграционные тесты моделей состава работ и спайна (шаг 5.1).

Реальная БД, savepoint-изоляция: все данные теста откатываются.
Проверяют persist/маппинг, M:N, enum-значения в БД и GIN на JSONB.
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.release_stage_milestone import (
    ReleaseStageMilestoneModel,
)
from backend.src.adapters.db.models.result import ResultModel
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    MilestoneType,
    PremiseCategory,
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
    saved = await repo.save(
        SpineCallLog(
            contract=SpineContract.K1,
            direction=SpineDirection.TO_SOD,
            status=SpineCallStatus.OK,
            external_ids=["SOD-BI-0001", "SOD-BI-0002"],
            duration_ms=42,
            payload_version="k1.v1",
            http_status=200,
            request_id="req-0001",
        )
    )

    loaded = await repo.list_recent(limit=10)
    assert [e.id for e in loaded] == [saved.id]
    assert loaded[0].external_ids == ["SOD-BI-0001", "SOD-BI-0002"]
    assert loaded[0].contract is SpineContract.K1

    found = (
        await session.execute(
            text(
                "SELECT count(*) FROM spine_call_log "
                "WHERE external_ids @> '[\"SOD-BI-0001\"]'::jsonb"
            )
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
