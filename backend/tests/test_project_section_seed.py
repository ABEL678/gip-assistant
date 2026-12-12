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
    PD_PRESET_13,
    PD_PRESET_LINEAR_10,
    PD_SECTION_CODES,
    PD_STAGES,
    PP_PRESET_5,
    PP_SECTION_CODES,
    PRESETS,
    RD_PRESET_11,
    RD_PRESET_LINEAR_2,
    RD_PRESET_RESIDENTIAL_10,
    RD_SECTION_CODES,
    SECTION_CODES_BY_STAGE,
    SectionPreset,
    preset_codes,
    preset_for,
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


#: Ожидаемые множества кодов пресетов — **дословно** справочник и матрица
#: пресетов СОД (контракт спайна ред. 2.5, §3.3/§3.3.1: `PRESETS`,
#: `PD_SECTION_CODES`, `RD_SECTION_CODES`, `PP_SECTION_CODES`).
_SOD_PP = {"ПЗ", "ПЗУ", "АР", "КР", "ИОС"}
_SOD_PD_NONLINEAR = {
    "ПЗ",
    "ПЗУ",
    "АР",
    "КР",
    "ИОС",
    "ТХ",
    "ПОС",
    "ООС",
    "ПБ",
    "ТБЭ",
    "ОДИ",
    "СМ",
    "ИД",
}
_SOD_PD_LINEAR = {
    "ПЗ",
    "ПО",
    "ТКР",
    "ЗС",
    "ПОС",
    "ООС",
    "ПБ",
    "ТБЭ",
    "СМ",
    "ИД",
}
_SOD_RD_RESIDENTIAL = {
    "АР",
    "КР",
    "КЖ",
    "КМ",
    "ОВ",
    "ВК",
    "ЭОМ",
    "СПА",
    "СС",
    "АК",
}
_SOD_RD_FULL = _SOD_RD_RESIDENTIAL | {"ТХ"}
_SOD_RD_LINEAR = {"СС", "АК"}

#: 12 комбинаций «стадия × тип объекта» и ожидаемый размер пресета.
_SOD_PRESET_SIZES: dict[tuple[str, str], int] = {
    ("PP", "residential"): 5,
    ("PP", "public"): 5,
    ("PP", "industrial"): 5,
    ("PP", "linear"): 5,
    ("PD", "residential"): 13,
    ("PD", "public"): 13,
    ("PD", "industrial"): 13,
    ("PD", "linear"): 10,
    ("RD", "residential"): 10,
    ("RD", "public"): 11,
    ("RD", "industrial"): 11,
    ("RD", "linear"): 2,
}

#: 16 кодов справочника ПД у СОД (13 разделов п. 3(1) + ПО/ТКР/ЗС п. 3(2)).
_SOD_PD_DICTIONARY = _SOD_PD_NONLINEAR | {"ПО", "ТКР", "ЗС"}

#: Линейные марки РД — только в справочнике, не в пресетах (решение В13).
_SOD_RD_LINEAR_MARKS = {"АД", "ПЖ", "ЭВ", "ЭК", "НВ", "НК", "ГСН", "ГСВ", "ТС", "ЭН"}


def test_presets_by_stage_and_object_type() -> None:
    """Пресет ГИП равен пресету СОД для каждой из 12 пар (§3.3.1).

    Контракт ред. 2.5: ПД — 13/13/13/10, РД — 10/11/11/2, ПП — 5/5/5/5.
    Неизвестная стадия даёт ПД-набор как исторический дефолт сида, тип объекта
    `None` (до первого pull К0-a, §3.1.1) — нелинейный набор своей стадии.
    """
    expected: dict[tuple[str, str], set[str]] = {
        ("PP", "residential"): _SOD_PP,
        ("PP", "public"): _SOD_PP,
        ("PP", "industrial"): _SOD_PP,
        ("PP", "linear"): _SOD_PP,
        ("PD", "residential"): _SOD_PD_NONLINEAR,
        ("PD", "public"): _SOD_PD_NONLINEAR,
        ("PD", "industrial"): _SOD_PD_NONLINEAR,
        ("PD", "linear"): _SOD_PD_LINEAR,
        ("RD", "residential"): _SOD_RD_RESIDENTIAL,
        ("RD", "public"): _SOD_RD_FULL,
        ("RD", "industrial"): _SOD_RD_FULL,
        ("RD", "linear"): _SOD_RD_LINEAR,
    }
    assert set(PRESETS) == set(_SOD_PRESET_SIZES)
    for key, size in _SOD_PRESET_SIZES.items():
        stage, object_type = key
        assert preset_codes(preset_for(stage, object_type)) == expected[key], key
        assert preset_codes(PRESETS[key]) == expected[key], key
        assert len(PRESETS[key]) == size, key
        assert [item.order for item in PRESETS[key]] == list(range(1, size + 1))

    # Enum-значения принимаются наравне со строками.
    from backend.src.domain.value_objects.enums import ObjectType

    assert preset_for(StageType.RD, ObjectType.LINEAR) == RD_PRESET_LINEAR_2

    # Стадия без типа объекта: нелинейный набор своей стадии (не линейный).
    assert preset_for_stage("PD") == PD_PRESET_13
    assert preset_for_stage(StageType.PD) == PD_PRESET_13
    assert preset_for_stage("PP") == PP_PRESET_5
    assert preset_for_stage(StageType.PP) == PP_PRESET_5
    assert preset_for_stage(StageType.RD) == RD_PRESET_11
    assert preset_for_stage(None) == DEFAULT_SECTION_PRESET
    assert preset_for_stage("XX") == DEFAULT_SECTION_PRESET
    assert preset_for_stage("EP") == DEFAULT_SECTION_PRESET
    assert preset_for("PD", "unknown") == PD_PRESET_13
    assert preset_for("RD", None) == RD_PRESET_11
    assert preset_for("PP", None) == PP_PRESET_5

    assert [item.order for item in RD_PRESET_11] == list(range(1, 12))
    assert [item.order for item in RD_PRESET_RESIDENTIAL_10] == list(range(1, 11))
    assert [item.order for item in PD_PRESET_LINEAR_10] == list(range(1, 11))


def test_every_preset_is_sod_subset() -> None:
    """Инвариант §3.3.1: пресет ⊆ справочник своей стадии; ПП ⊆ ПД-справочника.

    Заодно проверяются асимметрии решения В13/ред. 2.5: `ПО`/`ТКР`/`ЗС` есть
    только в `PD:linear`, линейные марки РД — только в справочнике.
    """
    for (stage, object_type), rows in PRESETS.items():
        allowed = set(SECTION_CODES_BY_STAGE[stage])
        assert preset_codes(rows) <= allowed, (stage, object_type)

    assert SECTION_CODES_BY_STAGE["PP"] == PD_SECTION_CODES
    assert SECTION_CODES_BY_STAGE["PD"] == PD_SECTION_CODES
    assert SECTION_CODES_BY_STAGE["RD"] == RD_SECTION_CODES
    assert set(PD_SECTION_CODES) == _SOD_PD_DICTIONARY
    assert len(PD_SECTION_CODES) == 16
    assert set(RD_SECTION_CODES) == _SOD_RD_FULL | _SOD_RD_LINEAR_MARKS
    assert len(RD_SECTION_CODES) == 21
    assert set(PP_SECTION_CODES) == _SOD_PP

    for object_type in ("residential", "public", "industrial"):
        codes = preset_codes(PRESETS[(StageType.PD.value, object_type)])
        assert not codes & {"ПО", "ТКР", "ЗС"}, object_type
    assert {"ПО", "ТКР", "ЗС"} <= preset_codes(
        PRESETS[(StageType.PD.value, "linear")]
    )
    for rows in PRESETS.values():
        assert not preset_codes(rows) & _SOD_RD_LINEAR_MARKS


def test_local_preset_edit_is_rejected() -> None:
    """Локальная правка пресета запрещена (Г2): гвард инварианта падает.

    Проверяется сам механизм, а не константы: набор с кодом вне справочника
    стадии, с неплотным порядком или с дублем кодов обязан дать `RuntimeError`.
    """
    from backend.src.domain.value_objects.section_presets import (
        _assert_presets_are_sod_subsets,
    )

    bad_code = {
        (StageType.PD.value, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("СХ", "Схема планировочной организации", 2),
        )
    }
    with pytest.raises(RuntimeError, match="вне справочника СОД"):
        _assert_presets_are_sod_subsets(bad_code)

    bad_order = {
        (StageType.PD.value, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("АР", "Архитектурные решения", 3),
        )
    }
    with pytest.raises(RuntimeError, match="порядок не сплошной"):
        _assert_presets_are_sod_subsets(bad_order)

    duplicated = {
        (StageType.PD.value, "residential"): (
            SectionPreset("ПЗ", "Пояснительная записка", 1),
            SectionPreset("ПЗ", "Пояснительная записка", 2),
        )
    }
    with pytest.raises(RuntimeError, match="дубли кодов"):
        _assert_presets_are_sod_subsets(duplicated)

    # Модульные пресеты гвард проходят (это же проверяет импорт модуля).
    _assert_presets_are_sod_subsets()


def test_pp_preset_is_exactly_five_sod_codes() -> None:
    """ПП-пресет — ровно пять кодов справочника СОД (§1.3.1) и ⊆ ПД-пресета.

    До шага Г1 набор подмножеством ПД-пресета не был (тот держал legacy `СХ` и
    `ИО`); после Г1 ПД-пресет и ПП-пресет говорят на одном словаре.
    """
    assert preset_codes(PP_PRESET_5) == _SOD_PP
    assert len(PP_PRESET_5) == 5
    assert [item.order for item in PP_PRESET_5] == list(range(1, 6))
    assert [item.code for item in PP_PRESET_5] == ["ПЗ", "ПЗУ", "АР", "КР", "ИОС"]
    assert all(item.name.strip() for item in PP_PRESET_5)
    assert preset_codes(PP_PRESET_5) < preset_codes(PD_PRESET_13)


def test_pd_preset_is_mirror_of_sod() -> None:
    """ПД-пресет — 13 кодов справочника СОД, кодов вне словаря нет (Г1/Г2)."""
    assert len(PD_PRESET_13) == 13
    assert DEFAULT_SECTION_PRESET is PD_PRESET_13
    assert PD_STAGES == {"PD"}
    assert preset_codes(PD_PRESET_13) == _SOD_PD_NONLINEAR
    assert not preset_codes(PD_PRESET_13) & {
        "СХ",
        "ИО",
        "ЭС",
        "ЭОМ",
        "ОВ",
        "ВК",
        "СС",
        "ГС",
        "ТК",
        "ПОД",
    }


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
            preset_for("PD", "residential"),
        )
        await session.commit()

    assert result.created == 13
    assert result.planned == 13
    assert result.existing == 0
    assert result.created_outside_preset == 0
    assert await _codes(project_id) == [item.code for item in PD_PRESET_13]


async def test_seed_rd_project_creates_rd_preset(
    seed_ctx: dict[str, UUID],
) -> None:
    """Проект стадии РД получает 11 марок РД (не 13 ПД).

    Тип объекта у проекта в фикстуре пуст (он приходит из СОД pull'ом К0-a),
    поэтому действует нелинейный набор стадии — 11 марок (с `ТХ`).
    """
    project_id = seed_ctx["rd_project_id"]
    async with AsyncSessionLocal() as session:
        result = await ensure_project_sections(
            SqlAlchemyProjectSectionRepository(session),
            project_id,
            preset_for("RD", None),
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
    assert second.existing == 13

    async with AsyncSessionLocal() as session:
        total = await session.scalar(
            select(func.count())
            .select_from(ProjectSectionModel)
            .where(ProjectSectionModel.project_id == project_id)
        )
    assert total == 13


async def test_rerun_keeps_manual_rename_and_order(
    seed_ctx: dict[str, UUID],
) -> None:
    """Сид не затирает ручные правки: `name` и `order` сохраняются."""
    project_id = seed_ctx["pd_project_id"]
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        await ensure_project_sections(repo, project_id, PD_PRESET_13)
        await session.commit()

        section_service = ProjectSectionService(repo)
        sections = await section_service.list_sections(project_id)
        target = next(s for s in sections if s.code == "АР")
        await section_service.update_section(
            target.id, name="Архитектурные решения (правка ГИПа)", order=99
        )
        await session.commit()

        rerun = await ensure_project_sections(repo, project_id, PD_PRESET_13)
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
    assert plan.planned == 13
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

        assert result.created == 14
        assert result.created_outside_preset == 1
        assert result.codes_created[-1] == "СП"

        extra = await repo.get_by_project_and_code(project_id, "СП")
    assert extra is not None
    assert extra.name == "СП"
    assert extra.order > max(item.order for item in PD_PRESET_13)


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

    assert result.created == 13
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

    assert result.created == 13
    assert "СП" not in await _codes(project_id)
