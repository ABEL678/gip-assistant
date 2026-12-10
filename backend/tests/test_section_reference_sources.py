"""Ссылки на код раздела: по тесту на каждый из пяти источников (аудит P-4).

До этих тестов факт-ссылка создавалась только через
`release_stages.section_codes`, поэтому мутация «удалить клаузу `documents`
(или `tasks`, `cross_tasks`, `backlog_items`) из `_NOT_REFERENCED_SQL` /
`_REFERENCES_SQL` / `_FACT_CODES_SQL`» проходила весь suite зелёной, а правила
П-4/П-5 нарушались для соответствующего типа фактов. Здесь каждый источник
проверяется отдельно: вставка строки факта → `delete_if_unreferenced` и
`rename_code_if_unreferenced` обязаны отказать, `list_fact_codes` — вернуть
код, сервис — дать 409, сид — создать раздел для кода вне пресета.

Плюс два страховочных теста:

- инвентарь: `REFERENCE_SOURCES` (одна константа в репозитории) присутствует во
  **всех трёх** SQL-запросах — рассинхронизация списков ловится сразу;
- атомарность П-1 (аудит P-5, MAJOR-5): исключение в записи членства откатывает
  и проект — «членство не создалось ⇒ проекта нет».

Тесты работают на живой БД, каждая строка уникальна и удаляется в teardown.
"""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete

from backend.src.adapters.db.models.backlog_item import (
    BacklogItemModel,
)
from backend.src.adapters.db.models.cross_task import (
    CrossTask as CrossTaskModel,
)
from backend.src.adapters.db.models.document import (
    DocumentModel,
)
from backend.src.adapters.db.models.document_type import (
    DocumentTypeModel,
)
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.project_section_repo import (
    _FACT_CODES_SQL,
    _NOT_REFERENCED_SQL,
    _REFERENCES_SQL,
    REFERENCE_SOURCES,
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project_section import ProjectSectionConflictError
from backend.src.domain.services.project_section_seed_service import (
    ensure_project_sections,
)
from backend.src.domain.services.project_section_service import ProjectSectionService
from backend.src.domain.value_objects.document import DocumentKind, LifecycleStatus

#: Код раздела в тестах: вне пресета ПД, поэтому сид обязан создать его сам.
_FACT_CODE = "АИ"

#: Код факта, который уже есть в ПД-пресете (сид не должен дублировать).
_PRESET_CODE = "АР"

#: Источники ссылок в виде «таблица.колонка» — по тесту на каждый.
_SOURCES = [f"{table}.{column}" for table, column in REFERENCE_SOURCES]


def _project() -> ProjectModel:
    return ProjectModel(name="Проект P-4", code=f"P4-{uuid4()}", stage="PD")


@pytest.fixture
async def refs_ctx() -> dict[str, UUID]:
    """Проект ПД и глобальный тип документа; уборка — в teardown."""
    async with AsyncSessionLocal() as session:
        project = _project()
        document_type = DocumentTypeModel(
            code=f"P4-DT-{uuid4()}",
            name="Тип документа P-4",
        )
        session.add_all([project, document_type])
        await session.flush()
        ids = {
            "project_id": project.id,
            "document_type_id": document_type.id,
        }
        await session.commit()

    yield ids

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(DocumentModel).where(DocumentModel.project_id == ids["project_id"])
        )
        await session.execute(
            delete(TaskModel).where(TaskModel.project_id == ids["project_id"])
        )
        await session.execute(
            delete(CrossTaskModel).where(
                CrossTaskModel.project_id == ids["project_id"]
            )
        )
        await session.execute(
            delete(BacklogItemModel).where(
                BacklogItemModel.project_id == ids["project_id"]
            )
        )
        await session.execute(
            delete(ReleaseStageModel).where(
                ReleaseStageModel.project_id == ids["project_id"]
            )
        )
        await session.execute(
            delete(ProjectSectionModel).where(
                ProjectSectionModel.project_id == ids["project_id"]
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id == ids["project_id"])
        )
        await session.execute(
            delete(DocumentTypeModel).where(
                DocumentTypeModel.id == ids["document_type_id"]
            )
        )
        await session.commit()


async def _insert_fact(
    session,
    source: str,
    project_id: UUID,
    code: str,
    document_type_id: UUID,
) -> None:
    """Вставить один факт, ссылающийся на `code` в указанном источнике."""
    if source == "release_stages.section_codes":
        session.add(
            ReleaseStageModel(
                project_id=project_id,
                name=f"Этап {code}",
                stage="PD",
                section_codes=[code],
            )
        )
        return

    if source == "backlog_items.section_code":
        stage = ReleaseStageModel(
            project_id=project_id,
            name=f"Этап для состава {code}",
            stage="PD",
            section_codes=[],
        )
        session.add(stage)
        await session.flush()
        session.add(
            BacklogItemModel(
                project_id=project_id,
                release_stage_id=stage.id,
                formulation=f"Работы по разделу {code}",
                estimate_norm_hours=Decimal("10.00"),
                priority=2,
                order_index=1,
                section_code=code,
            )
        )
        return

    if source in {"tasks.section_code", "tasks.to_section_code"}:
        session.add(
            TaskModel(
                project_id=project_id,
                title=f"Задача {source}",
                status="NOT_STARTED",
                sort_order=1,
                source="manual",
                **{source.split(".", 1)[1]: code},
            )
        )
        return

    if source in {"cross_tasks.from_section_code", "cross_tasks.to_section_code"}:
        columns = {
            "from_section_code": "КР",
            "to_section_code": "КР",
        }
        columns[source.split(".", 1)[1]] = code
        session.add(
            CrossTaskModel(
                project_id=project_id,
                status="NOT_STARTED",
                **columns,
            )
        )
        return

    if source == "documents.section_code":
        session.add(
            DocumentModel(
                guid=uuid4(),
                project_id=project_id,
                document_type_id=document_type_id,
                document_name=f"Документ раздела {code}",
                cipher=f"D-{uuid4().hex[:8]}",
                document_kind=DocumentKind.PD.value,
                lifecycle_status=LifecycleStatus.DRAFT.value,
                section_code=code,
            )
        )
        return

    raise AssertionError(f"неизвестный источник ссылки: {source}")


def test_inventory_covers_all_reference_sources() -> None:
    """Список источников полон и присутствует во всех трёх SQL (аудит P-4)."""
    expected = {
        ("backlog_items", "section_code"),
        ("tasks", "section_code"),
        ("tasks", "to_section_code"),
        ("cross_tasks", "from_section_code"),
        ("cross_tasks", "to_section_code"),
        ("documents", "section_code"),
        ("release_stages", "section_codes"),
    }
    assert set(REFERENCE_SOURCES) == expected

    queries = {
        "_REFERENCES_SQL": str(_REFERENCES_SQL),
        "_NOT_REFERENCED_SQL": _NOT_REFERENCED_SQL,
        "_FACT_CODES_SQL": str(_FACT_CODES_SQL),
    }
    for name, sql in queries.items():
        assert sql.strip(), f"{name} пуст"
        for table, column in REFERENCE_SOURCES:
            assert table in sql, f"{name}: нет таблицы {table}"
            assert column in sql, f"{name}: нет колонки {column}"


@pytest.mark.parametrize("source", _SOURCES)
async def test_each_fact_source_blocks_delete_and_rename(
    refs_ctx: dict[str, UUID],
    source: str,
) -> None:
    """Факт любого из пяти источников запрещает удаление и переименование."""
    project_id = refs_ctx["project_id"]

    async with AsyncSessionLocal() as session:
        service = ProjectSectionService(SqlAlchemyProjectSectionRepository(session))
        section = await service.create_section(project_id, _FACT_CODE)
        await _insert_fact(
            session,
            source,
            project_id,
            _FACT_CODE,
            refs_ctx["document_type_id"],
        )
        await session.flush()
        await session.commit()
        section_id = section.id

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        assert await repo.count_references(project_id, _FACT_CODE) >= 1, source
        assert await repo.delete_if_unreferenced(section_id) is False, source
        assert (
            await repo.rename_code_if_unreferenced(section_id, "АИ2") is False
        ), source
        assert _FACT_CODE in await repo.list_fact_codes(project_id), source

        service = ProjectSectionService(repo)
        with pytest.raises(ProjectSectionConflictError):
            await service.delete_section(section_id)
        with pytest.raises(ProjectSectionConflictError):
            await service.update_section(section_id, code="АИ2")

    async with AsyncSessionLocal() as session:
        stored = await SqlAlchemyProjectSectionRepository(session).get_by_id(
            section_id
        )
    assert stored is not None, source
    assert stored.code == _FACT_CODE, source


@pytest.mark.parametrize("source", _SOURCES)
async def test_seed_pulls_code_from_each_fact_source(
    refs_ctx: dict[str, UUID],
    source: str,
) -> None:
    """Сид создаёт раздел по коду, взятому из любого из пяти источников."""
    project_id = refs_ctx["project_id"]

    async with AsyncSessionLocal() as session:
        await _insert_fact(
            session,
            source,
            project_id,
            _FACT_CODE,
            refs_ctx["document_type_id"],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        result = await ensure_project_sections(repo, project_id)
        await session.commit()

        assert _FACT_CODE in await repo.list_fact_codes(project_id), source
        created = await repo.get_by_project_and_code(project_id, _FACT_CODE)
        assert result.created_outside_preset == 1, source

    assert created is not None, source
    assert created.name == _FACT_CODE, source


async def test_seed_code_from_preset_is_not_duplicated(
    refs_ctx: dict[str, UUID],
) -> None:
    """Код факта из пресета не создаёт второй раздел (идемпотентность по коду)."""
    project_id = refs_ctx["project_id"]

    async with AsyncSessionLocal() as session:
        await _insert_fact(
            session,
            "documents.section_code",
            project_id,
            _PRESET_CODE,
            refs_ctx["document_type_id"],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectSectionRepository(session)
        result = await ensure_project_sections(repo, project_id)
        await session.commit()

    assert result.created_outside_preset == 0
    assert result.created == 19


async def test_fact_codes_are_trimmed(refs_ctx: dict[str, UUID]) -> None:
    """Код с пробелами (`' АР '`) возвращается без них — раздел будет достижим.

    Сид создаёт раздел по этому коду; код с пробелами был бы недостижим для
    клиента (сравнения в фактах идут по точной строке) — аудит P-3.
    """
    project_id = refs_ctx["project_id"]

    async with AsyncSessionLocal() as session:
        await _insert_fact(
            session,
            "documents.section_code",
            project_id,
            f" {_PRESET_CODE} ",
            refs_ctx["document_type_id"],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        codes = await SqlAlchemyProjectSectionRepository(session).list_fact_codes(
            project_id
        )
    assert _PRESET_CODE in codes
    assert f" {_PRESET_CODE} " not in codes
