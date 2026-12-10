"""Разделы проекта (R1.3): DDL, ограничения БД, правила сервиса.

Тесты работают на живой БД (`gip_assistant`, данные тестовые), как и остальные
интеграционные тесты проекта (`test_project_members.py`): каждая строка
создаётся с уникальным `uuid` и удаляется в teardown.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.project_member_section import (
    ProjectMemberSection as ProjectMemberSectionModel,
)
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project_section import (
    ProjectSectionConflictError,
    ProjectSectionNotFoundError,
)
from backend.src.domain.services.backlog_item_service import validate_granularity
from backend.src.domain.services.project_section_service import ProjectSectionService
from backend.src.domain.value_objects.section_presets import (
    DEFAULT_SECTION_PRESET,
    PD_PRESET_19,
    preset_codes,
)


def _user() -> UserModel:
    return UserModel(
        name="Участник R1.3",
        email=f"r13-section-{uuid4()}@example.com",
        role="OBSERVER",
    )


def _project() -> ProjectModel:
    return ProjectModel(name="Проект R1.3", code=f"R13-{uuid4()}")


def _section(project_id: UUID, code: str, order: int = 0) -> ProjectSectionModel:
    return ProjectSectionModel(
        project_id=project_id,
        code=code,
        name=f"Раздел {code}",
        order=order,
    )


@pytest.fixture
async def sections_ctx() -> dict[str, UUID]:
    """Два проекта и пользователь-участник первого; уборка — в teardown."""
    async with AsyncSessionLocal() as session:
        project, other_project, user = _project(), _project(), _user()
        session.add_all([project, other_project, user])
        await session.flush()
        member = ProjectMemberModel(
            project_id=project.id,
            user_id=user.id,
            role_in_project="group_lead",
        )
        session.add(member)
        await session.flush()
        ids = {
            "project_id": project.id,
            "other_project_id": other_project.id,
            "user_id": user.id,
            "member_id": member.id,
        }
        await session.commit()

    yield ids

    async with AsyncSessionLocal() as session:
        project_ids = [ids["project_id"], ids["other_project_id"]]
        await session.execute(
            delete(ProjectMemberSectionModel).where(
                ProjectMemberSectionModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectSectionModel).where(
                ProjectSectionModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ReleaseStageModel).where(
                ReleaseStageModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id.in_(project_ids))
        )
        await session.execute(delete(UserModel).where(UserModel.id == ids["user_id"]))
        await session.commit()


# ---------- Пресеты ----------


def test_preset_has_nineteen_unique_codes() -> None:
    """19 кодов перенесены как есть; `DEFAULT_SECTION_PRESET` — тот же набор."""
    codes = preset_codes(PD_PRESET_19)
    assert len(PD_PRESET_19) == 19
    assert len(codes) == 19
    assert DEFAULT_SECTION_PRESET == PD_PRESET_19
    assert {"ПЗ", "АР", "КР", "ИД"} <= codes
    assert [item.order for item in PD_PRESET_19] == list(range(1, 20))


# ---------- Ограничения БД ----------


async def test_unique_code_in_project(sections_ctx: dict[str, UUID]) -> None:
    """`UNIQUE(project_id, code)`: второй такой же код в проекте отвергается."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        session.add(_section(project_id, "АР"))
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(_section(project_id, "АР", order=5))
            await session.flush()
        await session.rollback()


async def test_same_code_in_two_projects_allowed(
    sections_ctx: dict[str, UUID],
) -> None:
    """Код уникален **в проекте**: в другом проекте тот же код допустим."""
    async with AsyncSessionLocal() as session:
        session.add(_section(sections_ctx["project_id"], "КР"))
        session.add(_section(sections_ctx["other_project_id"], "КР"))
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        # Считаем только в двух тестовых проектах: с ревизии сида (R1.5) код
        # `КР` есть и у реальных проектов БД, поэтому глобальный count неверен.
        total = await session.scalar(
            select(func.count())
            .select_from(ProjectSectionModel)
            .where(
                ProjectSectionModel.code == "КР",
                ProjectSectionModel.project_id.in_(
                    [sections_ctx["project_id"], sections_ctx["other_project_id"]]
                ),
            )
        )
    assert total == 2


async def test_schema_constraints_and_indexes_present() -> None:
    """Имена ограничений и индексов ревизии M3 — как в модели."""
    async with AsyncSessionLocal() as session:
        constraints = await session.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid IN ('project_sections'::regclass, "
                "'project_member_sections'::regclass)"
            )
        )
        names = {row[0] for row in constraints.all()}

        indexes = await session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename IN ('project_sections', 'project_member_sections')"
            )
        )
        index_names = {row[0] for row in indexes.all()}

    assert {
        "uq_project_sections_project_code",
        "uq_project_sections_id_project",
        "ck_project_sections_code_not_blank",
        "ck_project_sections_name_not_blank",
        "uq_project_member_sections_member_section",
        "fk_project_member_sections_member_id_project",
        "fk_project_member_sections_section_id_project",
    } <= names
    assert {
        "ix_project_sections_project_order",
        "ix_project_member_sections_section",
    } <= index_names


async def test_blank_code_rejected_by_check(
    sections_ctx: dict[str, UUID],
) -> None:
    """`CHECK (btrim(code) <> '')`: пустой код не попадает в справочник."""
    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(_section(sections_ctx["project_id"], "   "))
            await session.flush()
        await session.rollback()


async def test_cascade_on_project_delete(sections_ctx: dict[str, UUID]) -> None:
    """Удаление проекта каскадом убирает его разделы и связи участников."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        section = _section(project_id, "ОВ")
        session.add(section)
        await session.flush()
        session.add(
            ProjectMemberSectionModel(
                project_id=project_id,
                project_member_id=sections_ctx["member_id"],
                project_section_id=section.id,
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(delete(ProjectModel).where(ProjectModel.id == project_id))
        await session.commit()

    async with AsyncSessionLocal() as session:
        sections_left = await session.scalar(
            select(func.count())
            .select_from(ProjectSectionModel)
            .where(ProjectSectionModel.project_id == project_id)
        )
        links_left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberSectionModel)
            .where(ProjectMemberSectionModel.project_id == project_id)
        )
    assert sections_left == 0
    assert links_left == 0


# ---------- Join-таблица участник ↔ раздел ----------


async def test_member_section_link_roundtrip(sections_ctx: dict[str, UUID]) -> None:
    """Раздел и участник одного проекта связываются; повтор отвергается."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        section = _section(project_id, "ВК")
        session.add(section)
        await session.flush()
        session.add(
            ProjectMemberSectionModel(
                project_id=project_id,
                project_member_id=sections_ctx["member_id"],
                project_section_id=section.id,
            )
        )
        await session.flush()
        await session.commit()
        section_id = section.id

    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(
                ProjectMemberSectionModel(
                    project_id=project_id,
                    project_member_id=sections_ctx["member_id"],
                    project_section_id=section_id,
                )
            )
            await session.flush()
        await session.rollback()


async def test_member_section_rejects_foreign_project_section(
    sections_ctx: dict[str, UUID],
) -> None:
    """Составной FK не даёт выдать участнику раздел **чужого** проекта.

    Именно поэтому `project_id` входит в составные FK, а не только в колонки:
    одиночные FK по `id` такой ошибки не видят.
    """
    async with AsyncSessionLocal() as session:
        foreign_section = _section(sections_ctx["other_project_id"], "ТК")
        session.add(foreign_section)
        await session.flush()
        await session.commit()
        foreign_section_id = foreign_section.id

    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(
                ProjectMemberSectionModel(
                    project_id=sections_ctx["project_id"],
                    project_member_id=sections_ctx["member_id"],
                    project_section_id=foreign_section_id,
                )
            )
            await session.flush()
        await session.rollback()


async def test_member_section_rejects_foreign_project_member(
    sections_ctx: dict[str, UUID],
) -> None:
    """Симметрично: участник другого проекта не закрепляется за разделом."""
    async with AsyncSessionLocal() as session:
        section = _section(sections_ctx["other_project_id"], "ЭС")
        session.add(section)
        await session.flush()
        await session.commit()
        section_id = section.id

    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(
                ProjectMemberSectionModel(
                    project_id=sections_ctx["other_project_id"],
                    project_member_id=sections_ctx["member_id"],
                    project_section_id=section_id,
                )
            )
            await session.flush()
        await session.rollback()


async def test_delete_section_cascades_links(sections_ctx: dict[str, UUID]) -> None:
    """Удаление раздела чистит связи участников (`ON DELETE CASCADE`)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        section = _section(project_id, "СС")
        session.add(section)
        await session.flush()
        await session.commit()
        section_id = section.id

    async with AsyncSessionLocal() as session:
        session.add(
            ProjectMemberSectionModel(
                project_id=project_id,
                project_member_id=sections_ctx["member_id"],
                project_section_id=section_id,
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectSectionModel).where(ProjectSectionModel.id == section_id)
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberSectionModel)
            .where(ProjectMemberSectionModel.project_section_id == section_id)
        )
    assert left == 0


async def test_delete_member_cascades_links(sections_ctx: dict[str, UUID]) -> None:
    """Удаление участника чистит его связи (`ON DELETE CASCADE`)."""
    project_id = sections_ctx["project_id"]
    member_id = sections_ctx["member_id"]
    async with AsyncSessionLocal() as session:
        section = _section(project_id, "ГС")
        session.add(section)
        await session.flush()
        section_id = section.id
        session.add(
            ProjectMemberSectionModel(
                project_id=project_id,
                project_member_id=member_id,
                project_section_id=section_id,
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectMemberModel).where(ProjectMemberModel.id == member_id)
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberSectionModel)
            .where(ProjectMemberSectionModel.project_member_id == member_id)
        )
    assert left == 0


# ---------- Сервис разделов ----------


async def test_service_create_defaults(sections_ctx: dict[str, UUID]) -> None:
    """`name` по умолчанию равен коду, `order` — в конец состава."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        first = await service.create_section(project_id, " АР ")
        second = await service.create_section(project_id, "КР")
        await session.commit()

        assert first.code == "АР"
        assert first.name == "АР"
        assert first.order == 0
        assert second.order == 1
        assert [s.code for s in await service.list_sections(project_id)] == [
            "АР",
            "КР",
        ]


async def test_service_rejects_duplicate_code(
    sections_ctx: dict[str, UUID],
) -> None:
    """Дубль кода в проекте — доменный конфликт (409), а не IntegrityError."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        await service.create_section(project_id, "ПЗ")
        with pytest.raises(ProjectSectionConflictError, match="уже занят"):
            await service.create_section(project_id, "ПЗ")
        await session.rollback()


async def test_service_rejects_empty_and_long_code(
    sections_ctx: dict[str, UUID],
) -> None:
    """Пустой и слишком длинный код — ошибка значения (422), не конфликт."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        with pytest.raises(ValueError, match="не может быть пустым"):
            await service.create_section(project_id, "  ")
        with pytest.raises(ValueError, match="длиннее 20"):
            await service.create_section(project_id, "О" * 21)
        await session.rollback()


async def test_service_renames_name_and_order(
    sections_ctx: dict[str, UUID],
) -> None:
    """`name` и `order` правятся свободно и без ссылок (правило П-4)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, "АР", order=1)
        updated = await service.update_section(
            section.id, name="Архитектурные решения", order=5
        )
        await session.commit()
        assert updated.code == "АР"
        assert updated.name == "Архитектурные решения"
        assert updated.order == 5


async def test_service_changes_code_without_references(
    sections_ctx: dict[str, UUID],
) -> None:
    """Код свободного раздела меняется (П-4 запрещает только при ссылках)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, "ИОС")
        updated = await service.update_section(section.id, code="ИО")
        await session.commit()
        assert updated.code == "ИО"


async def test_service_changes_code_rejected_when_referenced(
    sections_ctx: dict[str, UUID],
) -> None:
    """Ссылка из факта запрещает переименование кода (П-4 → 409)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, "АР")
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name="Этап ПД",
                stage="PD",
                section_codes=["АР"],
            )
        )
        await session.flush()
        with pytest.raises(ProjectSectionConflictError, match="используется"):
            await service.update_section(section.id, code="АРХ")
        await session.rollback()


async def test_service_deletes_unused_section(
    sections_ctx: dict[str, UUID],
) -> None:
    """Свободный раздел удаляется физически (признака `is_active` нет)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, "СМ")
        await service.delete_section(section.id)
        await session.commit()

        assert await service.list_sections(project_id) == []
        with pytest.raises(ProjectSectionNotFoundError):
            await service.delete_section(section.id)


async def test_service_refuses_to_delete_used_section(
    sections_ctx: dict[str, UUID],
) -> None:
    """Удаление используемого раздела — конфликт (П-5 → 409)."""
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, "ПБ")
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name="Этап ПД",
                stage="PD",
                section_codes=["ПБ"],
            )
        )
        await session.flush()
        with pytest.raises(ProjectSectionConflictError, match="удаление запрещено"):
            await service.delete_section(section.id)
        await session.rollback()


async def test_section_code_columns_untouched_by_section_delete(
    sections_ctx: dict[str, UUID],
) -> None:
    """`section_code` фактов — строки: удаление раздела их не меняет.

    До ревизии M4 в `release_stages.section_codes` нет FK, поэтому «сирота»
    возможна только в обход сервиса (прямой SQL). Тест фиксирует это
    поведение явно: защита от удаления — правило П-5 в сервисе, а не триггер
    БД; FK в фактах — отдельная ревизия M4 (подзадача R1.6).
    """
    project_id = sections_ctx["project_id"]
    async with AsyncSessionLocal() as session:
        section = _section(project_id, "ПОД")
        stage = ReleaseStageModel(
            project_id=project_id,
            name="Этап ПД",
            stage="PD",
            section_codes=["ПОД"],
        )
        session.add_all([section, stage])
        await session.flush()
        await session.commit()
        section_id, stage_id = section.id, stage.id

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectSectionModel).where(ProjectSectionModel.id == section_id)
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        stored = await session.get(ReleaseStageModel, stage_id)
    assert stored is not None
    assert stored.section_codes == ["ПОД"]


# ---------- Валидатор по кодам проекта ----------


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
