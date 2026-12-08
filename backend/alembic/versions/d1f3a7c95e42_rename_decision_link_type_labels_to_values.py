"""rename decision_link_type labels to enum values

Переименовывает метки PG-enum `decision_link_type` (decision_links.link_type)
из имён членов (`SEQUENTIAL`, `PARALLEL`, `NESTED`) в значения (`sequential`,
`parallel`, `nested`).

Причина: модель `DecisionLinkModel.link_type` получила `values_callable`
(единая enum-конвенция проекта: в БД хранится `.value` члена enum). До этой
миграции репозиторий писал `domain.link_type.value` (`sequential`) в тип с
UPPER-метками, из-за чего INSERT падал с
`invalid input value for enum decision_link_type: "sequential"`.

`ALTER TYPE ... RENAME VALUE` переименовывает метку у всех существующих строк —
отдельный UPDATE данных не нужен. На dev-БД таблица `decision_links` пуста,
но миграция корректна и при наличии строк.

Revision ID: d1f3a7c95e42
Revises: b7c1e9a4d3f8
Create Date: 2026-12-08 19:10:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd1f3a7c95e42'
down_revision: Union[str, None] = 'b7c1e9a4d3f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (PG-тип, метка-имя члена enum, метка-значение enum)
LABEL_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("decision_link_type", "SEQUENTIAL", "sequential"),
    ("decision_link_type", "PARALLEL", "parallel"),
    ("decision_link_type", "NESTED", "nested"),
)


def _rename_labels(pairs: tuple[tuple[str, str, str], ...]) -> None:
    """Переименовать метки enum-типов, у которых старая метка ещё существует."""
    values_sql = ",\n            ".join(
        f"('{type_name}', '{old_label}', '{new_label}')"
        for type_name, old_label, new_label in pairs
    )
    op.execute(
        sa.text(
            f"""
DO $$
DECLARE
    pair record;
BEGIN
    FOR pair IN
        SELECT * FROM (VALUES
            {values_sql}
        ) AS t(type_name, old_label, new_label)
    LOOP
        IF EXISTS (
            SELECT 1
            FROM pg_type pt
            JOIN pg_enum pe ON pe.enumtypid = pt.oid
            WHERE pt.typname = pair.type_name
              AND pe.enumlabel = pair.old_label
        ) THEN
            EXECUTE format(
                'ALTER TYPE %I RENAME VALUE %L TO %L',
                pair.type_name,
                pair.old_label,
                pair.new_label
            );
        END IF;
    END LOOP;
END $$;
"""
        )
    )


def upgrade() -> None:
    _rename_labels(LABEL_PAIRS)


def downgrade() -> None:
    _rename_labels(tuple((t, new, old) for t, old, new in LABEL_PAIRS))
