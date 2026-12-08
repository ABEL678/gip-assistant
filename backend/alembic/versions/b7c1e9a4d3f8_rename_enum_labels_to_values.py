"""rename enum labels to enum values (M2: единая enum-конвенция)

Переименовывает метки PG-enum-типов из имён членов (`PLAN`, `GOST`) в значения
(`plan`, `gost`) для колонок, которые после волны 1 Гигиены используют
`values_callable`:

- `goal_state`          (goals.state)          PLAN → plan, ...;
- `decision_state`      (decisions.state)      PLAN → plan, ...;
- `premise_category`    (premises.category)    CONTRACT → contract, ...;
- `norm_type`           (norms.norm_type)      GOST → gost, ....

`ALTER TYPE ... RENAME VALUE` переименовывает метку у всех существующих строк —
отдельный UPDATE данных не нужен.

Типы, которые на dev-БД уже хранят lowercase-метки, не трогаются (переименование
выполняется только если старая метка реально существует):

- `action_state`   (actions.state)   — создан миграцией f9eba6941cdf уже как lowercase;
- `change_status`  (changes.status)  — создан миграцией a1b2c3d4e5f7 уже как lowercase.

Вне области M2 (метки остаются как есть, решение владельца отдельно):
`decision_link_type` (decision_links.link_type) — колонка не входит в инвентаризацию
M2 из плана волны 1 и в этой миграции не меняется.

Revision ID: b7c1e9a4d3f8
Revises: 65999c8dbf97
Create Date: 2026-12-08 18:20:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b7c1e9a4d3f8'
down_revision: Union[str, None] = '65999c8dbf97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (PG-тип, метка-имя члена enum, метка-значение enum)
LABEL_PAIRS: tuple[tuple[str, str, str], ...] = (
    # goal_state — GoalState
    ("goal_state", "PLAN", "plan"),
    ("goal_state", "IN_PROGRESS", "in_progress"),
    ("goal_state", "ACHIEVED", "achieved"),
    ("goal_state", "CANCELLED", "cancelled"),
    # decision_state — DecisionState
    ("decision_state", "PLAN", "plan"),
    ("decision_state", "IN_PROGRESS", "in_progress"),
    ("decision_state", "ACCEPTED", "accepted"),
    ("decision_state", "CANCELLED", "cancelled"),
    ("decision_state", "REPLACED", "replaced"),
    # premise_category — PremiseCategory
    ("premise_category", "CONTRACT", "contract"),
    ("premise_category", "TZ", "tz"),
    ("premise_category", "CUSTOMER_REQUIREMENT", "customer_requirement"),
    ("premise_category", "SOURCE_DATA", "source_data"),
    ("premise_category", "NORM", "norm"),
    ("premise_category", "NPA", "npa"),
    ("premise_category", "BUREAUCRACY", "bureaucracy"),
    ("premise_category", "INTERNAL", "internal"),
    # norm_type — NormType
    ("norm_type", "GOST", "gost"),
    ("norm_type", "SNIP", "snip"),
    ("norm_type", "NPA", "npa"),
    ("norm_type", "XML_SCHEMA", "xml_schema"),
    ("norm_type", "OTHER", "other"),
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
