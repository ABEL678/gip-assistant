"""Тесты BacklogItemService: правило «вводная/решение → элемент» (шаг 5.1).

Интеграционные (реальная БД, savepoint-изоляция) + чистая функция
`validate_granularity` (DOMAIN.md §3.8).
"""

from decimal import Decimal
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.decision import DecisionModel
from backend.src.adapters.db.models.decision_premise import DecisionPremiseModel
from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.premise_repository import (
    SqlAlchemyPremiseRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.services.backlog_item_service import (
    BacklogItemService,
    validate_granularity,
)
from backend.src.domain.value_objects.enums import (
    DecisionState,
    PremiseCategory,
    ReleaseStageStatus,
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


async def _seed_project(
    session,
    *,
    prefix: str = "BL",
    section_codes: tuple[str, ...] = ("АР", "КР", "ПЗ"),
) -> object:
    """Проект + его разделы: допустимые коды берутся из `project_sections`."""
    project_id = uuid4()
    session.add(
        Project(
            id=project_id,
            name="Backlog Test Project",
            code=f"{prefix}-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    await session.flush()
    for order, code in enumerate(section_codes):
        session.add(
            ProjectSectionModel(
                project_id=project_id,
                code=code,
                name=code,
                order=order,
            )
        )
    await session.flush()
    return project_id


async def _seed_stage(
    session,
    project_id,
    *,
    status: ReleaseStageStatus = ReleaseStageStatus.IN_PROGRESS,
) -> ReleaseStage:
    repo = SqlAlchemyReleaseStageRepository(session)
    return await repo.save(
        ReleaseStage(
            project_id=project_id,
            name="Этап ПД",
            stage=StageType.PD,
            status=status,
            section_codes=["АР", "КР"],
        )
    )


async def _seed_premise(
    session,
    project_id,
    *,
    actual: bool = True,
) -> object:
    premise_id = uuid4()
    session.add(
        PremiseModel(
            id=premise_id,
            project_id=project_id,
            category=PremiseCategory.CONTRACT,
            name="Договор с заказчиком",
            actual=actual,
        )
    )
    await session.flush()
    return premise_id


async def _seed_decision(
    session,
    project_id,
    *,
    state: DecisionState,
    premise_ids: list | None = None,
) -> object:
    decision_id = uuid4()
    session.add(
        DecisionModel(
            id=decision_id,
            project_id=project_id,
            formulation="Разработать раздел АР в объёме ПД",
            state=state.value,
        )
    )
    await session.flush()
    for premise_id in premise_ids or []:
        session.add(
            DecisionPremiseModel(
                decision_id=decision_id,
                premise_id=premise_id,
            )
        )
    await session.flush()
    return decision_id


def _service(session) -> BacklogItemService:
    return BacklogItemService(
        backlog_repo=SqlAlchemyBacklogItemRepository(session),
        stage_repo=SqlAlchemyReleaseStageRepository(session),
        premise_repo=SqlAlchemyPremiseRepository(session),
        decision_repo=SqlAlchemyDecisionRepository(session),
        section_repo=SqlAlchemyProjectSectionRepository(session),
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_create_from_premise_happy(session):
    """Элемент создан из действующей вводной, premise_ids заполнены."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    premise_id = await _seed_premise(session, project_id)

    service = _service(session)
    item = await service.create_from_premise(
        premise_id=premise_id,
        release_stage_id=stage.id,
        formulation="Разработать раздел АР: планы, разрезы, узлы",
        estimate_norm_hours=Decimal("160"),
        priority=2,
        section_code="АР",
        order_index=1,
    )

    assert item.project_id == stage.project_id
    assert item.release_stage_id == stage.id
    assert item.premise_ids == [premise_id]
    assert item.source_decision_id is None
    assert item.granularity_warnings == []

    repo = SqlAlchemyBacklogItemRepository(session)
    assert await repo.premise_ids(item.id) == [premise_id]


@pytest.mark.asyncio(loop_scope="function")
async def test_create_from_premise_rejects_inactive(session):
    """actual=False → ValueError «вводная не действует», записи нет."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    premise_id = await _seed_premise(session, project_id, actual=False)

    service = _service(session)
    with pytest.raises(ValueError, match="вводная не действует"):
        await service.create_from_premise(
            premise_id=premise_id,
            release_stage_id=stage.id,
            formulation="Разработать раздел АР: планы и разрезы",
            estimate_norm_hours=Decimal("100"),
            priority=3,
            section_code="АР",
        )

    repo = SqlAlchemyBacklogItemRepository(session)
    assert await repo.list_by_stage(stage.id) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_create_from_premise_project_mismatch(session):
    """Вводная другого проекта → ValueError, записи нет."""
    project_id = await _seed_project(session, prefix="BL-A")
    other_project_id = await _seed_project(session, prefix="BL-B")
    stage = await _seed_stage(session, project_id)
    foreign_premise_id = await _seed_premise(session, other_project_id)

    service = _service(session)
    with pytest.raises(ValueError, match="разных проектов"):
        await service.create_from_premise(
            premise_id=foreign_premise_id,
            release_stage_id=stage.id,
            formulation="Разработать раздел КР: схемы и узлы",
            estimate_norm_hours=Decimal("90"),
            priority=3,
            section_code="КР",
        )

    repo = SqlAlchemyBacklogItemRepository(session)
    assert await repo.list_by_stage(stage.id) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_create_from_decision_requires_accepted(session):
    """PLAN → ошибка; ACCEPTED → source_decision_id и premise_ids решения."""
    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    premise_id = await _seed_premise(session, project_id)
    plan_decision_id = await _seed_decision(
        session, project_id, state=DecisionState.PLAN
    )

    service = _service(session)
    with pytest.raises(ValueError, match="решение не принято"):
        await service.create_from_decision(
            decision_id=plan_decision_id,
            release_stage_id=stage.id,
            formulation="Разработать раздел АР по решению ГИПа",
            estimate_norm_hours=Decimal("140"),
            priority=2,
            section_code="АР",
        )

    accepted_premise_id = await _seed_premise(session, project_id)
    accepted_decision_id = await _seed_decision(
        session,
        project_id,
        state=DecisionState.ACCEPTED,
        premise_ids=[premise_id, accepted_premise_id],
    )

    item = await service.create_from_decision(
        decision_id=accepted_decision_id,
        release_stage_id=stage.id,
        formulation="Разработать раздел АР по решению ГИПа",
        estimate_norm_hours=Decimal("140"),
        priority=2,
        section_code="АР",
    )

    assert item.source_decision_id == accepted_decision_id
    assert set(item.premise_ids) == {premise_id, accepted_premise_id}

    repo = SqlAlchemyBacklogItemRepository(session)
    assert set(await repo.premise_ids(item.id)) == {
        premise_id,
        accepted_premise_id,
    }


@pytest.mark.asyncio(loop_scope="function")
async def test_granularity_errors_and_warnings(session):
    """Ошибки блокируют создание, крупная оценка — предупреждение."""
    issues = validate_granularity(
        formulation="мелко",
        estimate_norm_hours=Decimal("0"),
        priority=6,
        section_code="XX",
        allowed_section_codes=["ПЗ"],
        order_index=-1,
    )
    error_fields = {i.field for i in issues if i.severity == "error"}
    assert {
        "formulation",
        "estimate_norm_hours",
        "priority",
        "section_code",
        "order_index",
    } <= error_fields
    assert not [i for i in issues if i.severity == "warning"]

    big = validate_granularity(
        formulation="Разработать весь комплект ПД по всем разделам",
        estimate_norm_hours=Decimal("1500"),
        priority=1,
        section_code="ПЗ",
        allowed_section_codes=["ПЗ"],
    )
    assert [i.severity for i in big] == ["warning"]
    assert "делить (критерий 5" in big[0].message

    project_id = await _seed_project(session)
    stage = await _seed_stage(session, project_id)
    premise_id = await _seed_premise(session, project_id)

    service = _service(session)
    with pytest.raises(ValueError, match="элемент не гранулярен"):
        await service.create_from_premise(
            premise_id=premise_id,
            release_stage_id=stage.id,
            formulation="Планы",
            estimate_norm_hours=Decimal("-5"),
            priority=9,
            section_code="НЕТ",
        )

    item = await service.create_from_premise(
        premise_id=premise_id,
        release_stage_id=stage.id,
        formulation="Разработать комплект ПД силами отдела",
        estimate_norm_hours=Decimal("1500"),
        priority=1,
        section_code="ПЗ",
    )
    assert [i.severity for i in item.granularity_warnings] == ["warning"]


# ---------- Валидатор по кодам проекта (перенесено из test_project_sections.py) ----------


def test_validator_uses_project_codes() -> None:
    """Код принимается, если он есть в справочнике **проекта**."""
    issues = validate_granularity(
        formulation="Разработать раздел АР: планы, разрезы",
        estimate_norm_hours=100,
        priority=2,
        section_code="АР",
        allowed_section_codes=["АР", "КР"],
    )
    assert issues == []


def test_validator_rejects_code_outside_project() -> None:
    """Код вне справочника проекта — ошибка «неизвестный код раздела»."""
    issues = validate_granularity(
        formulation="Разработать раздел КР: схемы",
        estimate_norm_hours=100,
        priority=2,
        section_code="КР",
        allowed_section_codes=["АР"],
    )
    fields = {i.field for i in issues if i.severity == "error"}
    assert "section_code" in fields
    assert "неизвестный код раздела" in issues[0].message


def test_validator_empty_project_registry_is_error() -> None:
    """Проект без разделов: ошибка «раздел ПП № 87 не задан» (не молчание)."""
    issues = validate_granularity(
        formulation="Разработать раздел АР: планы",
        estimate_norm_hours=100,
        priority=2,
        section_code="АР",
        allowed_section_codes=[],
    )
    assert [i.field for i in issues] == ["section_code"]
    assert "раздел ПП № 87 не задан" in issues[0].message
