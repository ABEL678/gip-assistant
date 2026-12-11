"""Сид разделов проекта (R1.5): пресеты по стадии, идемпотентность, dry-run.

Тесты работают на живой БД (`gip_assistant`, данные тестовые), как
`test_project_sections.py`: каждая строка создаётся с уникальным `uuid` и
удаляется в teardown.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.services.project_section_seed_service import (
    ensure_project_sections,
)
from backend.src.domain.services.project_section_service import ProjectSectionService
from backend.src.domain.value_objects.enums import StageType
from backend.src.domain.value_objects.section_presets import (
    DEFAULT_SECTION_PRESET,
    PD_PRESET_19,
    PD_STAGES,
    PP_PRESET_5,
    RD_PRESET_11,
    preset_codes,
    preset_for_stage,
)


def _project(stage: str = "PD") -> ProjectModel:
    return ProjectModel(name="Проект R1.5", code=f"R15-{uuid4()}", stage=stage)


@pytest.fixture
async def seed_ctx() -> dict[str, UUID]:
    """Проект ПД, проект РД; уборка — в teardown."""
    async with AsyncSessionLocal() as session:
        pd_project, rd_project = _project("PD"), _project("RD")
        session.add_all([pd_project, rd_project])
        await session.flush()
        ids = {
            "pd_project_id": pd_project.id,
            "rd_project_id": rd_project.id,
        }
        await session.commit()

    yield ids

    async with AsyncSessionLocal() as session:
        project_ids = [ids["pd_project_id"], ids["rd_project_id"]]
        await session.execute(
            delete(ReleaseStageModel).where(
                ReleaseStageModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectSectionModel).where(
                ProjectSectionModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id.in_(project_ids))
        )
        await session.commit()


async def _codes(project_id: UUID) -> list[str]:
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        return [section.code for section in await service.list_sections(project_id)]


# ---------- Пресеты по стадии ----------


def test_presets_by_stage() -> None:
    """ПП → 5 кодов, ПД → 19, РД → 11; неизвестная стадия — ПД.

    Контракт ред. 2.3, §1.3/§1.3.1: перечень стадий `PP`/`PD`/`RD`, у ПП свой
    пресет из пяти кодов. `EP` из перечня исключён, поэтому его код — уже
    «неизвестная стадия» и даёт ПД-пресет как дефолт сида.
    """
    assert preset_for_stage("PD") == PD_PRESET_19
    assert preset_for_stage(StageType.PD) == PD_PRESET_19
    assert preset_for_stage("PP") == PP_PRESET_5
    assert preset_for_stage(StageType.PP) == PP_PRESET_5
    assert preset_for_stage(StageType.RD) == RD_PRESET_11
    assert preset_for_stage(None) == DEFAULT_SECTION_PRESET
    assert preset_for_stage("XX") == DEFAULT_SECTION_PRESET
    assert preset_for_stage("EP") == DEFAULT_SECTION_PRESET

    rd_codes = preset_codes(RD_PRESET_11)
    assert len(RD_PRESET_11) == 11
    assert {"АР", "КР", "КЖ", "КМ", "ОВ", "ВК", "ЭОМ", "СПА", "СС", "АК", "ТХ"} == (
        rd_codes
    )
    assert [item.order for item in RD_PRESET_11] == list(range(1, 12))


def test_pp_preset_is_exactly_five_sod_codes() -> None:
    """ПП-пресет — ровно пять кодов справочников СОД (§1.3.1).

    Коды и наименования — как в справочнике стадии ПД у СОД. Подмножеством
    `PD_PRESET_19` набор при этом **не** является: legacy ПД-пресет ГИП держит
    старые обозначения тех же смыслов (`СХ` вместо `ПЗУ`, `ИО` вместо `ИОС`),
    расхождение зафиксировано в шапке `section_presets.py` и снимается
    синхронизацией с СОД, а не переименованием кодов в этом пакете.
    """
    assert preset_codes(PP_PRESET_5) == {"ПЗ", "ПЗУ", "АР", "КР", "ИОС"}
    assert len(PP_PRESET_5) == 5
    assert [item.order for item in PP_PRESET_5] == list(range(1, 6))
    assert [item.code for item in PP_PRESET_5] == ["ПЗ", "ПЗУ", "АР", "КР", "ИОС"]
    assert all(item.name.strip() for item in PP_PRESET_5)


def test_pd_preset_keeps_nineteen_codes() -> None:
    """ПД-пресет не изменился: 19 кодов, включая ИОС-соседей ПП-пресета."""
    assert len(PD_PRESET_19) == 19
    assert DEFAULT_SECTION_PRESET is PD_PRESET_19
    assert PD_STAGES == {"PD"}


# ---------- Сид нового проекта ----------


async def test_seed_pd_project_creates_preset(
    seed_ctx: dict[str, UUID],
) -> None:
    """Новый проект ПД получает все 19 разделов пресета в порядке `order`."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        result = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session),
            project_id,
            preset_for_stage("PD"),
        )
        await session.commit()

    assert result.created == 19
    assert result.planned == 19
    assert result.existing == 0
    assert result.created_outside_preset == 0
    assert await _codes(project_id) == [item.code for item in PD_PRESET_19]


async def test_seed_rd_project_creates_rd_preset(
    seed_ctx: dict[str, UUID],
) -> None:
    """Проект стадии РД получает 11 марок РД (не 19 ПД)."""
    project_id = seed_ctx["rd_project_id"]
    async with AsyncSessionLocal() as session:
        result = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session),
            project_id,
            preset_for_stage("RD"),
        )
        await session.commit()

    assert result.created == 11
    assert await _codes(project_id) == [item.code for item in RD_PRESET_11]


# ---------- Идемпотентность ----------


async def test_rerun_creates_nothing(seed_ctx: dict[str, UUID]) -> None:
    """Повторный запуск сида: `0 created`, дублей нет."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        await ensure_project_sections(repo, project_id)
        await session.commit()
        second = await ensure_project_sections(repo, project_id)
        await session.commit()

    assert second.created == 0
    assert second.planned == 0
    assert second.existing == 19

    async with AsyncSessionLocal() as session:
        total = await session.scalar(
            select(func.count())
            .select_from(ProjectSectionModel)
            .where(ProjectSectionModel.project_id == project_id)
        )
    assert total == 19


async def test_rerun_keeps_manual_rename_and_order(
    seed_ctx: dict[str, UUID],
) -> None:
    """Сид не затирает ручные правки: `name` и `order` сохраняются."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        await ensure_project_sections(repo, project_id, PD_PRESET_19)
        await session.commit()

        section_service = ProjectSectionService(repo)
        sections = await section_service.list_sections(project_id)
        target = next(s for s in sections if s.code == "АР")
        await section_service.update_section(
            target.id, name="Архитектурные решения (правка ГИПа)", order=99
        )
        await session.commit()

        rerun = await ensure_project_sections(repo, project_id, PD_PRESET_19)
        await session.commit()

    assert rerun.created == 0
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        renamed = await repo.get_by_project_and_code(project_id, "АР")
    assert renamed is not None
    assert renamed.name == "Архитектурные решения (правка ГИПа)"
    assert renamed.order == 99


# ---------- Dry-run ----------


async def test_dry_run_changes_nothing(seed_ctx: dict[str, UUID]) -> None:
    """`apply=False` считает план и не пишет в БД."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        plan = await ensure_project_sections(repo, project_id, apply=False)
        await session.commit()
        sections = await repo.list_by_project(project_id)

    assert plan.applied is False
    assert plan.planned == 19
    assert plan.created == 0
    assert sections == []

    # После плана реальный запуск создаёт ровно запланированное.
    async with AsyncSessionLocal() as session:
        applied = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session), project_id
        )
        await session.commit()
    assert applied.created == plan.planned


# ---------- Фактические коды вне пресета ----------


async def test_fact_codes_outside_preset_are_created(
    seed_ctx: dict[str, UUID],
) -> None:
    """Код факта вне пресета (`СП`) создаётся разделом `name = code`, в конец."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name="Этап ПД",
                stage="PD",
                section_codes=["АР", "СП"],
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        result = await ensure_project_sections(repo, project_id)
        await session.commit()

        assert result.created == 20
        assert result.created_outside_preset == 1
        assert result.codes_created[-1] == "СП"

        extra = await repo.get_by_project_and_code(project_id, "СП")
    assert extra is not None
    assert extra.name == "СП"
    assert extra.order > max(item.order for item in PD_PRESET_19)


async def test_fact_codes_inside_preset_do_not_duplicate(
    seed_ctx: dict[str, UUID],
) -> None:
    """Код факта, который уже есть в пресете, не создаётся вторым."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name="Этап ПД",
                stage="PD",
                section_codes=["АР", "КР"],
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        result = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session), project_id
        )
        await session.commit()

    assert result.created == 19
    assert result.created_outside_preset == 0


async def test_fact_codes_can_be_skipped(seed_ctx: dict[str, UUID]) -> None:
    """`include_fact_codes=False` — только пресет (режим `--preset` без добора)."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name="Этап ПД",
                stage="PD",
                section_codes=["СП"],
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        result = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session),
            project_id,
            include_fact_codes=False,
        )
        await session.commit()

    assert result.created == 19
    assert "СП" not in await _codes(project_id)
