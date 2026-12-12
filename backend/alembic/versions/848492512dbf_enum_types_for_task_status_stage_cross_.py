"""enum-типы для tasks.status, projects.stage, cross_tasks.status, import_logs.status

Долг №2 «рассинхрон тип поля ↔ перечисление»: четыре колонки были `VARCHAR`,
хотя домен и DTO уже типизированы перечислениями (`TaskStatus`, `StageType`,
`CrossTaskStatus`, `ImportStatus`). Неизвестное значение из БД доезжало до
Pydantic-валидации схемы ответа и давало `500` вместо внятного отказа.

Что делает миграция:

1. Создаёт четыре PostgreSQL enum-типа с именами, совпадающими с `name=` в
   моделях (`task_status`, `stage_type`, `cross_task_status`, `import_status`).
   В моделях `create_type=False` (правило AGENTS.md) — тип создаётся здесь,
   ровно один раз, `checkfirst=True` (повторный прогон не падает).
2. Переводит колонки на эти типы через `USING <col>::text::<type>`.
   Промежуточный `::text` обязателен: PostgreSQL не умеет неявный каст
   `varchar → enum`. Строки с метками вне перечня `USING` не пропустит —
   миграция падает громко, а не подменяет значение (правило Д2: молчаливая
   подстановка запрещена). На момент написания таблицы пусты
   (`tasks`/`projects`/`cross_tasks`/`import_logs` = 0 строк, база
   пересоздана по решению владельца).

Длины (`VARCHAR(20)`/`VARCHAR(10)`), `NOT NULL`, индексы и FK не меняются:
`idx_tasks_status` остаётся, `server_default` у колонок не было и нет
(default питоновский, в моделях).

Downgrade полностью обратен и данные не теряет: метки возвращаются в `VARCHAR`
через `::text` (значения сохраняются один-в-один), затем типы удаляются.
UPDATE-запросов, правил, триггеров и представлений миграция не создаёт и не
удаляет, поэтому «потерять правила» downgrade не может.

ВНИМАНИЕ: downgrade возвращает `VARCHAR`, т.е. откатывает и защиту от
неизвестных значений на уровне БД. Код, читающий эти колонки, готов к обоим
состояниям (`enums.py:enum_from_db` → 409 `unknown_enum_value`), поэтому
откат схемы не превращает отказ обратно в `500`.

Revision ID: 848492512dbf
Revises: 8d4b2f7c1a90
Create Date: 2026-12-12 14:44:57.029937

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '848492512dbf'
down_revision: Union[str, None] = '8d4b2f7c1a90'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Перечень «колонка → (enum-тип, метки, длина для отката)».
#: Метки — `values_callable`-значения доменных перечислений
#: (`domain/value_objects/enums.py`), порядок = порядок объявления членов.
_COLUMNS = (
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


def upgrade() -> None:
    bind = op.get_bind()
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
            existing_nullable=False,
            postgresql_using=f"{column}::text::{type_name}",
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Обратный порядок: сначала колонки → VARCHAR (данные сохраняются), затем типы.
    for table, column, type_name, labels, length in reversed(_COLUMNS):
        op.alter_column(
            table,
            column,
            existing_type=sa.Enum(*labels, name=type_name, create_type=False),
            type_=sa.VARCHAR(length=length),
            existing_nullable=False,
            postgresql_using=f"{column}::text",
        )
    for _table, _column, type_name, labels, _length in reversed(_COLUMNS):
        sa.Enum(*labels, name=type_name).drop(bind, checkfirst=True)
