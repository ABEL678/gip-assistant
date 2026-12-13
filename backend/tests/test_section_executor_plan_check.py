"""Третий рубеж проверки «свои силы + субподряд ≤ объём» — CHECK в БД.

Правка по аудиту планирования исполнителей (I-5): рубеж заявлен, но не был
покрыт ни одним автотестом (роут-тесты работают на фейковых репозиториях, а
CHECK исполняется только реальной БД). Здесь он исполняется по-настоящему:
вставка строки мимо домена с суммой больше объёма обязана упасть
`IntegrityError`, и запись не остаётся в таблице.

Реальная БД, SAVEPOINT-изоляция: строка теста откатывается.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.project_section import ProjectSection
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.models.section_executor_plan import (
    SectionExecutorPlanModel,
)
from backend.src.adapters.db.session import AsyncSessionLocal


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed_plan_refs(s):
    """Проект, этап и раздел, к которым можно привязать решение."""
    project = Project(
        id=uuid4(), name="CHECK Test", code=f"CHK-{uuid4().hex[:8]}", stage="PD"
    )
    s.add(project)
    await s.flush()
    stage = ReleaseStageModel(
        id=uuid4(),
        project_id=project.id,
        name="Этап ПД по договору",
        stage="PD",
        status="in_progress",
        planned_start_date=date(2026, 1, 5),
        planned_end_date=date(2026, 2, 27),
        section_codes=["АР"],
    )
    section = ProjectSection(
        id=uuid4(),
        project_id=project.id,
        code="АР",
        name="Архитектурные решения",
        order=1,
    )
    s.add_all([stage, section])
    await s.flush()
    return project.id, stage.id, section.id


def _plan(*, project_id, stage_id, section_id, own, subcontract, volume):
    return SectionExecutorPlanModel(
        id=uuid4(),
        project_id=project_id,
        release_stage_id=stage_id,
        project_section_id=section_id,
        section_code="АР",
        norm_hours_volume=Decimal(volume),
        own_hours=Decimal(own),
        subcontract_hours=Decimal(subcontract),
        required_executors=1,
        decided_at=datetime.now(UTC),
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_check_within_volume_rejects_split_over_volume(session) -> None:
    """`own + subcontract > norm_hours_volume` — IntegrityError на CHECK."""
    project_id, stage_id, section_id = await _seed_plan_refs(session)
    with pytest.raises(IntegrityError) as err:
        async with session.begin_nested():
            session.add(
                _plan(
                    project_id=project_id,
                    stage_id=stage_id,
                    section_id=section_id,
                    own="700",
                    subcontract="200",
                    volume="800",
                )
            )
            await session.flush()
    assert "ck_section_executor_plans_within_volume" in str(err.value)


@pytest.mark.asyncio(loop_scope="function")
async def test_check_within_volume_allows_sum_equal_to_volume(session) -> None:
    """Граница «сумма ровно равна объёму» проходит: рубеж — `<=`, а не `<`."""
    project_id, stage_id, section_id = await _seed_plan_refs(session)
    session.add(
        _plan(
            project_id=project_id,
            stage_id=stage_id,
            section_id=section_id,
            own="600",
            subcontract="200",
            volume="800",
        )
    )
    await session.flush()  # не должно бросить


@pytest.mark.asyncio(loop_scope="function")
async def test_check_hours_not_negative_rejects_negative_hours(session) -> None:
    """Второй CHECK — отрицательных часов не бывает (рубеж тоже исполняется)."""
    project_id, stage_id, section_id = await _seed_plan_refs(session)
    with pytest.raises(IntegrityError) as err:
        async with session.begin_nested():
            session.add(
                _plan(
                    project_id=project_id,
                    stage_id=stage_id,
                    section_id=section_id,
                    own="-10",
                    subcontract="0",
                    volume="800",
                )
            )
            await session.flush()
    assert "ck_section_executor_plans_hours_not_negative" in str(err.value)
