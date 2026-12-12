"""Шаг 0 миграции `848492512dbf`: порядок «снять `NOT NULL` → нормализовать».

**МАРКЕР: нужна БД (`requires_db`).** Офлайн-рендер `alembic upgrade --sql`
показывает текст `UPDATE`, но не его исполнимость, а тесты схемы
(`test_enum_mismatch.py`) читают метаданные модели, поэтому дефект класса N-1
(порядок шагов миграции) не ловился ничем (N-2 повторной проверки аудита,
`docs/audit/2026-12-15-gip-enum-mismatch.md`).

Проверка идёт на **одноразовой схеме `scratch_*`** в откатываемой транзакции:
создаются `NOT NULL`-таблица и три строки-мусора, проигрывается новый порядок
шагов (0а `DROP NOT NULL` → 0б нормализация → `CREATE TYPE` → `USING`), после
чего транзакция откатывается — в `public` и в `alembic_version` ничего не
остаётся. Второй тест проигрывает прежний (дефектный) порядок «нормализация до
снятия `NOT NULL`» и требует падения `NOT NULL` — это доказательство, что
дефект настоящий, а не гипотетический. Третий тест прибивает порядок в коде
`upgrade()` без БД: если блоки вернуть местами, он упадёт первым.

Проверка на текущей dev-базе бессмысленна: там колонки уже nullable, поэтому
шаг 0 «проходит» при любом порядке (именно эта ловушка описана в N-1).
"""

import importlib.util
import inspect
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError

from backend.src.adapters.db.session import engine

pytestmark = pytest.mark.requires_db

#: Метки типа scratch-таблицы: одно валидное значение и два «мусора».
_LABELS = ("NOT_STARTED", "IN_PROGRESS", "DONE")
_ROWS = ("IN_PROGRESS", "GARBAGE", "REWORK")


def _load_migration():
    """Загрузить модуль миграции по пути (имя модуля начинается с цифры)."""
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "848492512dbf_enum_types_for_task_status_stage_cross_.py"
    )
    spec = importlib.util.spec_from_file_location("gip_enum_migration_step0", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prepare_scratch(conn: sa.Connection, schema: str, table: str) -> None:
    """Создать scratch-схему и таблицу `VARCHAR NOT NULL` с мусорными строками.

    `SET LOCAL search_path` — чтобы функции миграции (они обращаются к таблице
    неквалифицированным именем) работали со scratch-объектами, а не с боевыми.
    """
    conn.execute(sa.text(f"CREATE SCHEMA {schema}"))
    conn.execute(sa.text(f"SET LOCAL search_path TO {schema}"))
    conn.execute(sa.text(f"CREATE TABLE {table} (status varchar(20) NOT NULL)"))
    for value in _ROWS:
        conn.execute(sa.text(f"INSERT INTO {table} (status) VALUES ('{value}')"))


def _labels_sql(labels: tuple[str, ...]) -> str:
    """Метки как SQL-литералы (константы модуля теста, не ввод)."""
    return ", ".join(f"'{label}'" for label in labels)


def _not_null_flag(conn: sa.Connection, table: str) -> bool:
    """`attnotnull` колонки `status` scratch-таблицы (с учётом search_path)."""
    return bool(
        conn.execute(
            sa.text(
                "SELECT attnotnull FROM pg_attribute "
                f"WHERE attrelid = '{table}'::regclass AND attname = 'status'"
            )
        ).scalar_one()
    )


async def _in_rolled_back_transaction(
    body: Callable[[sa.Connection], None],
) -> None:
    """Выполнить `body` в транзакции, которая **всегда** откатывается."""
    async with engine.connect() as conn:
        trans = await conn.begin()
        try:
            await conn.run_sync(body)
        finally:
            await trans.rollback()


async def test_new_order_drops_not_null_then_normalizes() -> None:
    """Новый порядок (0а → 0б → `CREATE TYPE` → `USING`) исполним на мусоре.

    Ровно те строки, на которых прежний порядок падал: `NOT NULL` снимается
    первым, поэтому обнуление нераспознанного значения проходит, а `USING`
    уже видит только метки из перечня.
    """
    module = _load_migration()
    token = uuid.uuid4().hex[:8]
    schema = f"scratch_{token}"
    table = "step0_t"
    type_name = f"step0_status_{token}"
    columns = ((table, "status", type_name, _LABELS, 20),)
    legacy_map = ((table, "status", "REWORK", "IN_PROGRESS"),)

    def body(conn: sa.Connection) -> None:
        _prepare_scratch(conn, schema, table)
        with Operations.context(MigrationContext.configure(conn)):
            # Шаг 0а: снять NOT NULL — обязан идти первым.
            module._drop_not_null(columns=columns)
            assert _not_null_flag(conn, table) is False, (
                "шаг 0а не снял NOT NULL — нормализация в NULL невозможна"
            )
            # Шаг 0б: нормализация после снятия NOT NULL.
            module._normalize_values(columns=columns, legacy_map=legacy_map)
            values = conn.execute(
                sa.text(f"SELECT status FROM {table} ORDER BY status NULLS LAST")
            ).scalars().all()
            assert values == ["IN_PROGRESS", "IN_PROGRESS", None], (
                f"нормализация дала {values!r}: ожидалось REWORK→IN_PROGRESS, "
                "GARBAGE→NULL, валидное значение без изменений"
            )
            # Шаги 1–2 нового порядка: CREATE TYPE → ALTER ... USING.
            conn.execute(
                sa.text(f"CREATE TYPE {type_name} AS ENUM ({_labels_sql(_LABELS)})")
            )
            conn.execute(
                sa.text(
                    f"ALTER TABLE {table} ALTER COLUMN status TYPE {type_name} "
                    f"USING status::text::{type_name}"
                )
            )
            rendered = conn.execute(
                sa.text(
                    "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                    f"WHERE attrelid = '{table}'::regclass AND attname = 'status'"
                )
            ).scalar_one()
            assert rendered == type_name, f"колонка осталась {rendered!r}"
            final = conn.execute(
                sa.text(f"SELECT status::text FROM {table} ORDER BY status NULLS LAST")
            ).scalars().all()
            assert final == ["IN_PROGRESS", "IN_PROGRESS", None]

    await _in_rolled_back_transaction(body)


async def test_old_order_is_rejected_by_not_null() -> None:
    """Прежний порядок (нормализация до `DROP NOT NULL`) падает `NOT NULL`.

    Тест-сторож: он фиксирует, что перестановка блоков — не косметика.
    """
    module = _load_migration()
    token = uuid.uuid4().hex[:8]
    schema = f"scratch_{token}"
    table = "step0_t"
    columns = ((table, "status", f"step0_status_{token}", _LABELS, 20),)
    legacy_map = ((table, "status", "REWORK", "IN_PROGRESS"),)

    def body(conn: sa.Connection) -> None:
        _prepare_scratch(conn, schema, table)
        with Operations.context(MigrationContext.configure(conn)):
            with pytest.raises(DBAPIError) as exc:
                module._normalize_values(columns=columns, legacy_map=legacy_map)
        assert "violates not-null constraint" in str(exc.value), (
            "ожидалось падение NOT NULL на строке вне перечня, получено "
            f"{exc.value!r}"
        )

    await _in_rolled_back_transaction(body)


def test_upgrade_calls_blocks_in_fixed_order() -> None:
    """Порядок в `upgrade()`: `_drop_not_null` → `_normalize_values` → типы.

    Проверка без БД и без перечисления шагов: она читает исходник `upgrade()`,
    поэтому падает, если блоки вернут местами.
    """
    module = _load_migration()
    source = inspect.getsource(module.upgrade)
    drop_at = source.index("_drop_not_null(")
    normalize_at = source.index("_normalize_values(")
    create_type_at = source.index(".create(bind")
    assert drop_at < normalize_at, (
        "в upgrade() нормализация стоит до снятия NOT NULL — это дефект N-1"
    )
    assert normalize_at < create_type_at, (
        "в upgrade() CREATE TYPE стоит до нормализации — USING упадёт на "
        "значении вне перечня"
    )
