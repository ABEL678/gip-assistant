"""пакет 2 методик: дерево причин и корректирующие действия

Пакет 2 плана `docs/tasks/management_methods_plan.md` (онтология DOMAIN
§6.1–§6.2). Миграция **только additive**: существующие таблицы, колонки и
значения enum не меняются, данные не переписываются.

* `root_cause_nodes` — узлы дерева причин сбоя («5 почему» и диаграмма
  Исикавы — две визуализации одного дерева). Факт-источник адресуется
  полиморфной парой `(source_type, source_id)` без FK (прецедент
  `external_id_links`) плюс `source_key` (external_id замечания в протоколе);
* `corrective_actions` — корректирующие действия PDCA «Act»: якорь — корневая
  причина или релиз-этап разбора цикла; `approve` создаёт черновик
  `Goal`/`Task` (`linked_goal_id` / `linked_task_id`);
* enum-типы `cause_source_type` и `corrective_action_state` создаются здесь
  (`create_type=False` в моделях — правило AGENTS.md);
* `uq_root_cause_nodes_one_root` — частичный уникальный индекс: одна корневая
  причина на дерево; `source_key` в индексе через `COALESCE`, иначе
  NULL-ключи не конфликтовали бы.

Откат безопасен: таблицы (в порядке FK) и enum-типы удаляются целиком.

Revision ID: c4e6a9d2f8b1
Revises: f3a8c2d7b1e4
Create Date: 18.12.2026
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c4e6a9d2f8b1"
down_revision: str | Sequence[str] | None = "f3a8c2d7b1e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Новые enum-типы: имя → значения (порядок = порядок в перечислении).
NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "cause_source_type",
        ("remark", "stop_flag", "overdue_task", "presentation_rejected"),
    ),
    (
        "corrective_action_state",
        ("proposed", "approved", "rejected", "done"),
    ),
)


def _enum(name: str) -> postgresql.ENUM:
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.create_table(
        "root_cause_nodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", _enum("cause_source_type"), nullable=False),
        sa.Column(
            "source_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("source_key", sa.String(length=100), nullable=True),
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("root_cause_nodes.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("text", sa.String(length=1000), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=True),
        sa.Column(
            "is_root_cause",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "depth",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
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
        sa.CheckConstraint(
            "depth >= 0 AND depth <= 8",
            name="ck_root_cause_nodes_depth_range",
        ),
        sa.CheckConstraint(
            "length(btrim(text)) > 0",
            name="ck_root_cause_nodes_text_not_empty",
        ),
    )
    op.create_index(
        "uq_root_cause_nodes_one_root",
        "root_cause_nodes",
        [
            "source_type",
            "source_id",
            sa.text("COALESCE(source_key, '')"),
        ],
        unique=True,
        postgresql_where=sa.text("is_root_cause"),
    )
    op.create_index(
        "ix_root_cause_nodes_project", "root_cause_nodes", ["project_id"]
    )
    op.create_index(
        "ix_root_cause_nodes_source",
        "root_cause_nodes",
        ["source_type", "source_id", "source_key"],
    )
    op.create_index(
        "ix_root_cause_nodes_parent", "root_cause_nodes", ["parent_id"]
    )

    op.create_table(
        "corrective_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "root_cause_node_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("root_cause_nodes.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "release_stage_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("release_stages.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("formulation", sa.String(length=1000), nullable=False),
        sa.Column(
            "state",
            _enum("corrective_action_state"),
            nullable=False,
            server_default=sa.text("'proposed'"),
        ),
        sa.Column(
            "linked_goal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("goals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "linked_task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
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
        sa.CheckConstraint(
            "root_cause_node_id IS NOT NULL OR release_stage_id IS NOT NULL",
            name="ck_corrective_actions_anchor",
        ),
        sa.CheckConstraint(
            "length(btrim(formulation)) > 0",
            name="ck_corrective_actions_formulation_not_empty",
        ),
    )
    op.create_index(
        "ix_corrective_actions_project", "corrective_actions", ["project_id"]
    )
    op.create_index(
        "ix_corrective_actions_root_cause",
        "corrective_actions",
        ["root_cause_node_id"],
    )
    op.create_index(
        "ix_corrective_actions_release_stage",
        "corrective_actions",
        ["release_stage_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_corrective_actions_release_stage", table_name="corrective_actions"
    )
    op.drop_index(
        "ix_corrective_actions_root_cause", table_name="corrective_actions"
    )
    op.drop_index(
        "ix_corrective_actions_project", table_name="corrective_actions"
    )
    op.drop_table("corrective_actions")
    op.drop_index("ix_root_cause_nodes_parent", table_name="root_cause_nodes")
    op.drop_index("ix_root_cause_nodes_source", table_name="root_cause_nodes")
    op.drop_index("ix_root_cause_nodes_project", table_name="root_cause_nodes")
    op.drop_index(
        "uq_root_cause_nodes_one_root", table_name="root_cause_nodes"
    )
    op.drop_table("root_cause_nodes")

    bind = op.get_bind()
    for name, _values in reversed(NEW_ENUM_TYPES):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
