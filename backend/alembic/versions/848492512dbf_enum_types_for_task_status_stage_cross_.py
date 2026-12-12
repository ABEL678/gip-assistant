"""enum-типы для tasks.status, projects.stage, cross_tasks.status, import_logs.status

Долг №2 «рассинхрон тип поля ↔ перечисление»: четыре колонки были `VARCHAR`,
хотя домен и DTO уже типизированы перечислениями (`TaskStatus`, `StageType`,
`CrossTaskStatus`, `ImportStatus`). Неизвестное значение из БД доезжало до
Pydantic-валидации схемы ответа и давало `500` вместо внятного отказа.

Что делает миграция (порядок шагов обязателен):

0. **Снятие `NOT NULL` → нормализация значений → `CREATE TYPE` → `USING`**
   (правка по вердикту аудита пакета «долг №2», M-3; порядок «снятие
   `NOT NULL` → нормализация» — по второму вердикту, N-1):

   0а. `DROP NOT NULL` на четырёх колонках. Обязательно **первым**:
       PostgreSQL проверяет `NOT NULL` на каждой обновляемой строке, поэтому
       `UPDATE ... SET <col> = NULL` в `NOT NULL`-колонку падает
       `NotNullViolationError` на первой же строке вне перечня (на пустых
       таблицах дефект невидим — `UPDATE` не трогает ни одной строки).

   0б. Нормализация значений. `ALTER ... USING <col>::text::<type>` падает на
       любой метке вне перечня, поэтому до `CREATE TYPE` значения сводятся к
       перечню:

   - `cross_tasks.status`: метка `REWORK` (сохранённая прошлым кодом
     `matrix_service._aggregate_status`) переводится в `IN_PROGRESS` —
     задача на доработке агрегируется как обычная незавершённая (решение
     владельца B-1); такой метки в типе `cross_task_status` нет;
   - остальные значения вне перечня в четырёх колонках сводятся к `NULL`
     (молчаливая подстановка первого члена перечисления запрещена — правило
     Д2; дефектная строка остаётся видимой, терпимое чтение помечает её
     `status=None` + `status_raw`);
   - `NOT NULL` к этому шагу уже снят (0а): свести значение к `NULL` можно
     только в nullable-колонку.

   Числа до/после (dev-база `gip_assistant`, 15.12.2026): `tasks` 0/0,
   `projects` 0/0, `cross_tasks` 0/0 (`REWORK` — 0), `import_logs` 0/0.
   Таблицы пусты, поэтому фактических правок на dev-базе нет; шаг нужен для
   копий, поднятых из бэкапа или промежуточного коммита.

1. Создаёт четыре PostgreSQL enum-типа с именами, совпадающими с `name=` в
   моделях (`task_status`, `stage_type`, `cross_task_status`, `import_status`).
   В моделях `create_type=False` (правило AGENTS.md) — тип создаётся здесь,
   ровно один раз, `checkfirst=True` (повторный прогон не падает).
2. Переводит колонки на эти типы через `USING <col>::text::<type>`.
   Промежуточный `::text` обязателен: PostgreSQL не умеет неявный каст
   `varchar → enum`. Значения вне перечня к этому шагу уже сведены к `NULL`
   шагом 0 — если появилось новое (пришло между шагами), миграция всё равно
   падает громко, а не подменяет значение.

Длины (`VARCHAR(20)`/`VARCHAR(10)`), индексы и FK не меняются:
`idx_tasks_status` остаётся, `server_default` у колонок не было и нет
(default питоновский, в моделях). `NOT NULL` снят шагом 0 — это цена
нормализации «нераспознанное → NULL»; запись пустого статуса закрыта в коде
(`enums.status_for_write`: изменение строки с нераспознанным статусом —
внятный отказ 409 `unknown_enum_value`).

Downgrade возвращает `VARCHAR` через `::text` (значения сохраняются
один-в-один), затем удаляет типы; `NOT NULL` не восстанавливает — иначе
откат упал бы на нормализованных `NULL` (правок данных откат не делает).
UPDATE-запросов, правил, триггеров и представлений, кроме нормализации шага
0, миграция не создаёт и не удаляет.

ВНИМАНИЕ: downgrade возвращает `VARCHAR`, т.е. откатывает и защиту от
неизвестных значений на уровне БД. Код, читающий эти колонки, готов к обоим
состояниям (`enums.status_from_db` → `status=None` + `status_raw`, 409 на
записи), поэтому откат схемы не превращает отказ обратно в `500`.

Revision ID: 848492512dbf
Revises: 8d4b2f7c1a90
Create Date: 2026-12-12 14:44:57.029937

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "848492512dbf"
down_revision: str | None = "8d4b2f7c1a90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Один элемент перечня `_COLUMNS`: таблица, колонка, имя PG-типа, метки,
#: длина VARCHAR для отката.
_ColumnSpec = tuple[str, str, str, tuple[str, ...], int]

#: Перечень «(таблица, колонка, enum-тип, метки, длина для отката)».
#: Метки — `values_callable`-значения доменных перечислений
#: (`domain/value_objects/enums.py`), порядок = порядок объявления членов.
#: Тест `test_enum_mismatch.test_migration_columns_match_domain_enums`
#: сверяет этот кортеж с перечислениями и с именем типа колонки модели.
_COLUMNS: tuple[_ColumnSpec, ...] = (
    (
        "tasks",
        "status",
        "task_status",
        ("NOT_STARTED", "IN_PROGRESS", "REVIEW", "REWORK", "DONE", "CANCELLED"),
        20,
    ),
    (
        "projects",
        "stage",
        "stage_type",
        ("PP", "PD", "RD"),
        10,
    ),
    (
        "cross_tasks",
        "status",
        "cross_task_status",
        ("NOT_STARTED", "IN_PROGRESS", "WAITING_INFO", "DONE", "OVERDUE"),
        20,
    ),
    (
        "import_logs",
        "status",
        "import_status",
        ("SUCCESS", "PARTIAL", "FAILED"),
        20,
    ),
)

#: Значения, которые прежний код писал в колонку, но которых нет в перечне
#: типа. `REWORK` в `cross_tasks.status` — след матрицы «есть доработка →
#: REWORK» (B-1): задача на доработке агрегируется как `IN_PROGRESS`.
_LEGACY_VALUE_MAP = (
    ("cross_tasks", "status", "REWORK", "IN_PROGRESS"),
)


def _sql_literal_list(labels: Sequence[str]) -> str:
    """Список меток как SQL-литералы (метки — константы модуля, не ввод)."""
    return ", ".join(f"'{label}'" for label in labels)


def _drop_not_null(columns: Sequence[_ColumnSpec] = _COLUMNS) -> None:
    """Шаг 0а: снять `NOT NULL` с четырёх колонок.

    Обязательно **до** `_normalize_values()`: PostgreSQL проверяет `NOT NULL`
    на каждой обновляемой строке, поэтому `UPDATE ... SET <col> = NULL` в
    `NOT NULL`-колонку падает `NotNullViolationError` на первой же строке вне
    перечня. На пустых таблицах порядок невидим (`UPDATE` не обновляет строк),
    на копии из бэкапа — обрывает миграцию (дефект N-1 повторной проверки
    аудита; тест `backend/tests/test_migration_step0.py`).
    """
    for table, column, _type_name, _labels, length in columns:
        op.alter_column(
            table,
            column,
            existing_type=sa.VARCHAR(length=length),
            nullable=True,
        )


def _normalize_values(
    columns: Sequence[_ColumnSpec] = _COLUMNS,
    legacy_map: Sequence[tuple[str, str, str, str]] = _LEGACY_VALUE_MAP,
) -> None:
    """Шаг 0б: свести значения четырёх колонок к перечню будущего типа.

    Выполняется **после** `_drop_not_null()` (иначе `UPDATE ... = NULL`
    падает на `NOT NULL`, N-1) и **до** `CREATE TYPE`/`ALTER COLUMN ... USING`
    (иначе `USING` упадёт на первой метке вне перечня).
    """
    # Осознанные legacy-значения: переводятся в доменный эквивалент.
    for table, column, legacy, target in legacy_map:
        op.execute(
            sa.text(
                # f-строка собрана из констант модуля (_LEGACY_VALUE_MAP), не из
                # ввода, поэтому подстановка безопасна; `noqa: S608` не нужен —
                # правило не включено в конфигурации ruff, а каталог
                # `alembic/versions` из `ruff check backend/` исключён (N-7).
                f"UPDATE {table} SET {column} = '{target}' "
                f"WHERE {column} = '{legacy}'"
            )
        )
    # Всё остальное вне перечня — в NULL: подстановка «первого члена»
    # запрещена (Д2), строка помечается терпимым чтением (`status_raw`).
    for table, column, _type_name, labels, _length in columns:
        op.execute(
            sa.text(
                # Метки — константы `_COLUMNS`, SQL собирается из них же (N-7).
                f"UPDATE {table} SET {column} = NULL "
                f"WHERE {column} IS NOT NULL "
                f"AND {column} NOT IN ({_sql_literal_list(labels)})"
            )
        )


def upgrade() -> None:
    bind = op.get_bind()

    # Шаг 0а: снять NOT NULL (без этого нормализация в NULL невозможна).
    _drop_not_null()
    # Шаг 0б: нормализация значений — после снятия NOT NULL, до CREATE TYPE.
    _normalize_values()

    # Ось A: типы (create_type=False в моделях — создаём здесь, один раз).
    for _table, _column, type_name, labels, _length in _COLUMNS:
        sa.Enum(*labels, name=type_name).create(bind, checkfirst=True)

    # Ось B: колонки. `::text` — единственный надёжный путь varchar → enum.
    for table, column, type_name, labels, length in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=sa.VARCHAR(length=length),
            type_=sa.Enum(*labels, name=type_name, create_type=False),
            existing_nullable=True,
            postgresql_using=f"{column}::text::{type_name}",
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Обратный порядок: сначала колонки → VARCHAR (данные сохраняются), затем
    # типы. NULL остаётся NULL, NOT NULL не восстанавливается: иначе откат
    # упал бы на строках, нормализованных шагом 0.
    for table, column, type_name, labels, length in reversed(_COLUMNS):
        op.alter_column(
            table,
            column,
            existing_type=sa.Enum(*labels, name=type_name, create_type=False),
            type_=sa.VARCHAR(length=length),
            nullable=True,
        )
    for _table, _column, type_name, labels, _length in reversed(_COLUMNS):
        sa.Enum(*labels, name=type_name).drop(bind, checkfirst=True)
