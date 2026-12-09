"""fix pre-existing type drift: project_standards.value JSON -> JSONB

Долг из шага 4.2/5.1 (TASKS.md §4): `alembic check` показывал 3 расхождения
типов. Сверка с БД 09.12.2026 (information_schema.columns):

- `project_standards.value` — в БД `json`, в модели `JSONB` → этот ALTER;
- `result_goals.created_at` — в БД уже `timestamp with time zone`,
  в модели был `DateTime` (naive) → исправлены только метаданные модели;
- `standard_goals.created_at` — аналогично, миграция не нужна.

Пред-проверка `value::jsonb`: колонка имеет тип `json`, поэтому PostgreSQL
гарантирует валидность JSON в каждом значении; `value` объявлена NOT NULL
(NULL-значений быть не может). На dev-БД на момент миграции строк 0.
На стендах с данными конвертация `value::jsonb` корректна для любого
валидного json-документа.

Поэтому единственная операция миграции — смена типа этой колонки
(и её server_default), никакие другие таблицы и колонки не затрагиваются.

Блокировка: `ALTER TABLE … ALTER COLUMN … TYPE` берёт ACCESS EXCLUSIVE на
`project_standards` (параллельные чтения/записи блокируются на время
операции). На стендах с данными миграцию выполнять в окне обслуживания;
`downgrade` (`jsonb → json`) берёт ту же блокировку. На dev-БД (0 строк)
операция мгновенная.

Revision ID: 8f3c1a7d2b64
Revises: 97e9e6e85214
Create Date: 2026-12-09
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "8f3c1a7d2b64"
down_revision: Union[str, None] = "97e9e6e85214"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    """project_standards.value: json -> jsonb (default тоже переводим)."""
    op.alter_column(
        "project_standards",
        "value",
        existing_type=postgresql.JSON(),
        existing_nullable=False,
        type_=postgresql.JSONB(),
        postgresql_using="value::jsonb",
    )
    op.alter_column(
        "project_standards",
        "value",
        existing_type=postgresql.JSONB(),
        existing_nullable=False,
        server_default=sa.text("'{}'::jsonb"),
    )


def downgrade() -> None:
    """Симметрично: jsonb -> json."""
    op.alter_column(
        "project_standards",
        "value",
        existing_type=postgresql.JSONB(),
        existing_nullable=False,
        type_=postgresql.JSON(),
        postgresql_using="value::json",
    )
    op.alter_column(
        "project_standards",
        "value",
        existing_type=postgresql.JSON(),
        existing_nullable=False,
        server_default=sa.text("'{}'::json"),
    )
