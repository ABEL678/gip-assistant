"""section executor plans: решение руководителя раздела по исполнителям

Новые таблицы (см. `docs/context/DATABASE.md`):

* `section_executor_plans` — распределение объёма работ раздела между своими
  силами и субподрядом, адресуется парой «этап договора + раздел»;
* `section_executor_plan_history` — append-only история решений (кто/когда/что
  было и что стало), по образцу `task_status_history`.

Почему объём хранится снимком: объём работ приходит из К4 (`burnup[]`) и
меняется от снимка к снимку, а решение проверялось по конкретному объёму —
без снимка история переставала бы объяснять собственные числа.

`ck_section_executor_plans_within_volume` — серверный рубеж правила «свои силы +
субподряд не больше объёма»: домен проверяет то же самое до записи (409), но
прямая запись в БД мимо домена не должна создавать нераспределённый минус.

Миграция только файлом: на dev база не пересоздаётся, накат — отдельным шагом
владельца (`alembic upgrade head` из `backend/`).

Revision ID: c7d3e5f9a1b2
Revises: e4b7c1a9d2f6
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c7d3e5f9a1b2"
down_revision: str | Sequence[str] | None = "e4b7c1a9d2f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "section_executor_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "release_stage_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("release_stages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("project_sections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section_code", sa.String(length=50), nullable=False),
        sa.Column(
            "norm_hours_volume", sa.Numeric(10, 2), nullable=False
        ),
        sa.Column("required_executors", sa.SmallInteger(), nullable=True),
        sa.Column(
            "own_hours",
            sa.Numeric(10, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "subcontract_hours",
            sa.Numeric(10, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "decided_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "release_stage_id",
            "project_section_id",
            name="uq_section_executor_plans_stage_section",
        ),
        sa.CheckConstraint(
            "own_hours >= 0 AND subcontract_hours >= 0",
            name="ck_section_executor_plans_hours_not_negative",
        ),
        sa.CheckConstraint(
            "own_hours + subcontract_hours <= norm_hours_volume",
            name="ck_section_executor_plans_within_volume",
        ),
    )
    op.create_index(
        "ix_section_executor_plans_project_stage",
        "section_executor_plans",
        ["project_id", "release_stage_id"],
    )

    op.create_table(
        "section_executor_plan_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("section_executor_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("old_own_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("old_subcontract_hours", sa.Numeric(10, 2), nullable=True),
        sa.Column("new_own_hours", sa.Numeric(10, 2), nullable=False),
        sa.Column("new_subcontract_hours", sa.Numeric(10, 2), nullable=False),
        sa.Column("norm_hours_volume", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "changed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "action IN ('created', 'updated')",
            name="ck_section_executor_plan_history_action_valid",
        ),
    )
    op.create_index(
        "ix_section_executor_plan_history_plan",
        "section_executor_plan_history",
        ["plan_id", "changed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_section_executor_plan_history_plan",
        table_name="section_executor_plan_history",
    )
    op.drop_table("section_executor_plan_history")
    op.drop_index(
        "ix_section_executor_plans_project_stage",
        table_name="section_executor_plans",
    )
    op.drop_table("section_executor_plans")
