"""Частичный уникальный индекс `uq_root_cause_nodes_one_root` — на уровне БД (m-3).

Гарантия «ровно одна корневая причина на дерево» держится на PostgreSQL:
домен снимает прежнюю пометку, но два одновременных `mark-root` (и прямая
запись) конфликтуют именно в индексе
`(source_type, source_id, COALESCE(source_key, '')) WHERE is_root_cause`.

Проверяются определение индекса в модели и объявление в миграции (прецедент
`test_rfi_open_cause_unique_index.py`) и — дополнительно к нему — сам индекс на
живой БД: два `is_root_cause=true` в одном дереве с `source_key IS NULL` дают
`IntegrityError`, а разные `source_key` замечаний протокола — разные деревья и
допустимы.

Работа с БД повторяет прецедент `test_project_sections.py`: проект и узлы
создаются с уникальными `uuid` и удаляются в teardown.
"""

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.root_cause import RootCauseNodeModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.value_objects.enums import CauseSourceType

INDEX_NAME = "uq_root_cause_nodes_one_root"
MIGRATION_FILE = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "c4e6a9d2f8b1_management_methods_p2_cause_analysis.py"
)


def _index():
    for idx in RootCauseNodeModel.__table__.indexes:
        if idx.name == INDEX_NAME:
            return idx
    raise AssertionError(
        f"индекс {INDEX_NAME} не объявлен в модели root_cause_nodes"
    )


def _where(index) -> str:
    return " ".join(str(index.dialect_options["postgresql"]["where"]).split())


def _node(
    project_id: UUID,
    source_id: UUID,
    *,
    source_key: str | None = None,
    is_root_cause: bool = False,
) -> RootCauseNodeModel:
    return RootCauseNodeModel(
        project_id=project_id,
        source_type=CauseSourceType.REMARK,
        source_id=source_id,
        source_key=source_key,
        text="причина",
        is_root_cause=is_root_cause,
        depth=0,
    )


@pytest.fixture
async def root_cause_ctx() -> dict[str, UUID]:
    """Проект под дерево причин; узлы и проект удаляются в teardown."""
    async with AsyncSessionLocal() as session:
        project = ProjectModel(
            name="Проект дерева причин m-3", code=f"RC-IDX-{uuid4()}"
        )
        session.add(project)
        await session.flush()
        ids = {"project_id": project.id, "source_id": uuid4()}
        await session.commit()

    yield ids

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(RootCauseNodeModel).where(
                RootCauseNodeModel.project_id == ids["project_id"]
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id == ids["project_id"])
        )
        await session.commit()


# ---------- определение индекса: модель и миграция ----------


def test_one_root_index_is_unique_partial():
    """Уникальный и только для помеченных корневых причин."""
    index = _index()

    assert index.unique is True
    where = _where(index)
    assert "is_root_cause" in where


def test_one_root_index_ddl_is_postgres_partial_unique():
    """DDL из модели — `CREATE UNIQUE INDEX ... WHERE ...` с COALESCE ключа."""
    ddl = str(
        CreateIndex(_index()).compile(dialect=postgresql.dialect())
    )

    assert "CREATE UNIQUE INDEX" in ddl
    assert INDEX_NAME in ddl
    assert "COALESCE(source_key, '')" in ddl
    assert "WHERE is_root_cause" in ddl


def test_migration_declares_one_root_index():
    """Миграция объявляет тот же индекс (модель и миграция не разъехались)."""
    assert MIGRATION_FILE.exists(), f"нет файла миграции {MIGRATION_FILE}"
    source = MIGRATION_FILE.read_text(encoding="utf-8")

    assert INDEX_NAME in source
    assert "COALESCE(source_key, '')" in source
    assert "is_root_cause" in source


# ---------- сам индекс на живой БД ----------


async def test_second_root_cause_in_same_tree_is_rejected(
    root_cause_ctx: dict[str, UUID],
) -> None:
    """Два `is_root_cause=true` в одном дереве (ключ NULL) → IntegrityError."""
    project_id = root_cause_ctx["project_id"]
    source_id = root_cause_ctx["source_id"]

    async with AsyncSessionLocal() as session:
        session.add(_node(project_id, source_id, is_root_cause=True))
        await session.flush()
        session.add(_node(project_id, source_id, is_root_cause=True))
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()


async def test_root_causes_with_different_source_keys_are_allowed(
    root_cause_ctx: dict[str, UUID],
) -> None:
    """Разные `source_key` замечаний — разные деревья: вторая корневая допустима."""
    project_id = root_cause_ctx["project_id"]
    source_id = root_cause_ctx["source_id"]

    async with AsyncSessionLocal() as session:
        session.add(
            _node(project_id, source_id, source_key="R-1", is_root_cause=True)
        )
        session.add(
            _node(project_id, source_id, source_key="R-2", is_root_cause=True)
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(RootCauseNodeModel).where(
                    RootCauseNodeModel.project_id == project_id
                )
            )
        ).scalars().all()

    assert {row.source_key for row in rows} == {"R-1", "R-2"}
