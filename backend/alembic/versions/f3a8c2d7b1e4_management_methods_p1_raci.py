"""пакет 1 методик: tasks.priority + таблица raci_assignments

Шаг 1.1 плана `docs/tasks/management_methods_plan.md` (решения владельца
Д1, Д2). Миграция **только additive**: существующие колонки и значения enum
не меняются, данные не переписываются.

* `tasks.priority` — `SmallInteger NULL` 1–5 (шкала как у `goals`/
  `backlog_items`), `ck_tasks_priority_range` — диапазон на уровне БД;
* таблица `raci_assignments` — RACI-роли A/C/I на объектах проекта
  (Task / BacklogItem / Decision; полиморфная пара `object_type, object_id`
  без FK — прецедент `external_id_links`). **R** (responsible) остаётся в
  `tasks.assignee_id` (решение Д1), в таблицу не пишется;
* enum-типы `raci_object_type` и `raci_role` создаются здесь
  (`create_type=False` в моделях — правило AGENTS.md);
* `uq_raci_assignments_accountable` — частичный уникальный индекс: ровно
  один `accountable` на объект (второй INSERT отвергает БД);
* `ck_raci_assignments_one_subject` — у роли ровно один субъект:
  `user_id` xor `section_code`.

Откат безопасен: таблица и enum-типы удаляются целиком, колонка
`tasks.priority` снимается вместе с ограничением.

Revision ID: f3a8c2d7b1e4
Revises: c7d3e5f9a1b2
Create Date: 17.12.2026
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f3a8c2d7b1e4"
down_revision: str | Sequence[str] | None = "c7d3e5f9a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Новые enum-типы: имя → значения (порядок = порядок в перечислении).
NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("raci_object_type", ("task", "backlog_item", "decision")),
    ("raci_role", ("accountable", "consulted", "informed")),
)


def _enum(name: str) -> postgresql.ENUM:
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.add_column(
        "tasks",
        sa.Column("priority", sa.SmallInteger(), nullable=True),
    )
    op.create_check_constraint(
        "ck_tasks_priority_range",
        "tasks",
        "priority IS NULL OR (priority BETWEEN 1 AND 5)",
    )

    op.create_table(
        "raci_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("object_type", _enum("raci_object_type"), nullable=False),
        sa.Column(
            "object_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("role", _enum("raci_role"), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("section_code", sa.String(length=20), nullable=True),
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
            "object_type",
            "object_id",
            "role",
            "user_id",
            name="uq_raci_assignments_object_role_user",
        ),
        sa.UniqueConstraint(
            "object_type",
            "object_id",
            "role",
            "section_code",
            name="uq_raci_assignments_object_role_section",
        ),
        sa.CheckConstraint(
            "(user_id IS NOT NULL) <> (section_code IS NOT NULL)",
            name="ck_raci_assignments_one_subject",
        ),
    )
    op.create_index(
        "uq_raci_assignments_accountable",
        "raci_assignments",
        ["object_type", "object_id"],
        unique=True,
        postgresql_where=sa.text("role = 'accountable'"),
    )
    op.create_index(
        "ix_raci_assignments_object",
        "raci_assignments",
        ["object_type", "object_id"],
    )
    op.create_index(
        "ix_raci_assignments_project",
        "raci_assignments",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_raci_assignments_project", table_name="raci_assignments")
    op.drop_index("ix_raci_assignments_object", table_name="raci_assignments")
    op.drop_index("uq_raci_assignments_accountable", table_name="raci_assignments")
    op.drop_table("raci_assignments")
    op.drop_constraint("ck_tasks_priority_range", "tasks", type_="check")
    op.drop_column("tasks", "priority")

    bind = op.get_bind()
    for name, _values in reversed(NEW_ENUM_TYPES):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
