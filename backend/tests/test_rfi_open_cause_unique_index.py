"""И-4 аудита RFI-предложения: один открытый RFI на причину — на уровне БД.

Серверная дедупликация (`RfiProposalService._deduplicate`) подавляет
предложение, если по причине уже есть открытый RFI, но два параллельных
подтверждения (`POST .../rfis/from-proposal`) проходят её одновременно.
Гарантию даёт частичный уникальный индекс в PostgreSQL: проверяются
определение в модели (миграция Alembic пишется по нему вручную — autogenerate
здесь не запускается) и сам файл миграции, чтобы модель и миграция не
разъехались.

Тест намеренно не ходит в БД: dev-база миграцию не получала
(«миграция — только файлом»), а определение индекса проверяемо без неё.
"""

from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex

from backend.src.adapters.db.models.task import Task

INDEX_GOAL = "uq_tasks_rfi_open_cause_goal"
INDEX_DECISION = "uq_tasks_rfi_open_cause_decision"
MIGRATION_FILE = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "e4b7c1a9d2f6_rfi_open_cause_unique.py"
)


def _index(name: str):
    for idx in Task.__table__.indexes:
        if idx.name == name:
            return idx
    raise AssertionError(f"индекс {name} не объявлен в модели tasks")


def _where(index) -> str:
    return " ".join(str(index.dialect_options["postgresql"]["where"]).split())


def test_open_cause_goal_index_is_unique_partial():
    """Индекс по причине-цели: уникальный и только для открытых RFI."""
    index = _index(INDEX_GOAL)

    assert index.unique is True
    assert [c.name for c in index.columns] == ["rfi_cause_goal_id"]
    where = _where(index)
    assert "is_rfi = true" in where
    assert "rfi_cause_goal_id IS NOT NULL" in where
    # Закрытые и зарегистрированные RFI новый запрос не блокируют
    assert "'closed'" in where and "'registered'" in where
    assert "NOT IN" in where


def test_open_cause_decision_index_is_unique_partial():
    """Индекс по причине-решению: та же гарантия для второй причины."""
    index = _index(INDEX_DECISION)

    assert index.unique is True
    assert [c.name for c in index.columns] == ["rfi_cause_decision_id"]
    where = _where(index)
    assert "is_rfi = true" in where
    assert "rfi_cause_decision_id IS NOT NULL" in where
    assert "'closed'" in where and "'registered'" in where
    assert "NOT IN" in where


def test_open_cause_index_ddl_is_postgres_partial_unique():
    """DDL из модели — `CREATE UNIQUE INDEX ... WHERE ...` для PostgreSQL."""
    ddl = str(
        CreateIndex(_index(INDEX_GOAL)).compile(
            dialect=postgresql.dialect()
        )
    )

    assert "CREATE UNIQUE INDEX" in ddl
    assert INDEX_GOAL in ddl
    assert "WHERE" in ddl


def test_migration_declares_both_open_cause_indexes():
    """Миграция объявляет те же два индекса (модель и миграция не разъехались)."""
    assert MIGRATION_FILE.exists(), f"нет файла миграции {MIGRATION_FILE}"
    source = MIGRATION_FILE.read_text(encoding="utf-8")

    assert INDEX_GOAL in source
    assert INDEX_DECISION in source
    assert source.count("unique=True") == 2
    assert "is_rfi = true" in source
    assert "NOT IN ('closed', 'registered')" in source
