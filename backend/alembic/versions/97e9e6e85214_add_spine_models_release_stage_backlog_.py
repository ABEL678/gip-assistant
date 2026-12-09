"""add spine models (release stage, backlog item, external id link, spine call log)

Revision ID: 97e9e6e85214
Revises: 4a2e7c9f1b63
Create Date: 2026-12-09

Шаг 5.1: модели состава работ + реестр ExternalId + каркас журнала спайна.

Только новые объекты: 8 enum-типов и 7 таблиц. Существующие таблицы
(results, premises, decisions, tasks, agent_logs, …) не изменяются —
ни одного ALTER/DROP по ним в миграции нет (план 5.1 §5).

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "97e9e6e85214"
down_revision: str | None = "4a2e7c9f1b63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Новые PG-типы: (имя типа, значения). Значения — values StrEnum (нижний регистр).
NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("release_stage_status", ("plan", "in_progress", "accepted", "closed", "cancelled")),
    ("milestone_type", ("acceptance", "expertise")),
    ("backlog_item_state", ("draft", "ready", "in_progress", "done", "cancelled")),
    (
        "external_id_object_type",
        ("backlog_item", "task", "increment", "deliverable", "decision", "rfi"),
    ),
    ("external_id_source", ("sod", "assistant")),
    ("spine_contract", ("K1", "K2", "K3", "K4", "K5")),
    ("spine_direction", ("to_sod", "from_sod")),
    ("spine_call_status", ("ok", "failed", "timeout", "skipped")),
)


def _enum(name: str) -> postgresql.ENUM:
    """Ссылка на уже созданный тип (без повторного CREATE TYPE)."""
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Enum-типы — явно, до таблиц.
    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # 2. release_stages — релиз-этап.
    op.create_table(
        "release_stages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(300), nullable=False),
        # StageType — строка с именем члена (EP/PP/PD/RD), как tasks.status.
        sa.Column("stage", sa.String(10), nullable=False),
        sa.Column("status", _enum("release_stage_status"), nullable=False),
        sa.Column("planned_start_date", sa.Date(), nullable=True),
        sa.Column("planned_end_date", sa.Date(), nullable=True),
        sa.Column("actual_start_date", sa.Date(), nullable=True),
        sa.Column("actual_end_date", sa.Date(), nullable=True),
        sa.Column(
            "section_codes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("idx_release_stages_project", "release_stages", ["project_id"])
    op.create_index("idx_release_stages_status", "release_stages", ["status"])
    op.create_index("idx_release_stages_stage", "release_stages", ["stage"])
    op.create_index(
        "idx_release_stages_sections",
        "release_stages",
        ["section_codes"],
        postgresql_using="gin",
    )

    # 3. release_stage_results — M:N ReleaseStage ↔ Result.
    op.create_table(
        "release_stage_results",
        sa.Column(
            "release_stage_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("release_stages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "result_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("results.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_release_stage_results_result",
        "release_stage_results",
        ["result_id"],
    )

    # 4. release_stage_milestones — вехи приёмки/экспертизы.
    op.create_table(
        "release_stage_milestones",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "release_stage_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("release_stages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("formulation", sa.String(500), nullable=False),
        sa.Column("milestone_type", _enum("milestone_type"), nullable=False),
        sa.Column("planned_date", sa.Date(), nullable=True),
        sa.Column("actual_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_release_stage_milestones_stage",
        "release_stage_milestones",
        ["release_stage_id"],
    )
    op.create_index(
        "idx_release_stage_milestones_planned",
        "release_stage_milestones",
        ["planned_date"],
    )

    # 5. backlog_items — элемент состава работ.
    op.create_table(
        "backlog_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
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
        sa.Column("formulation", sa.String(1000), nullable=False),
        sa.Column("estimate_norm_hours", sa.Numeric(10, 2), nullable=False),
        sa.Column("priority", sa.SmallInteger(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("state", _enum("backlog_item_state"), nullable=False),
        sa.Column("section_code", sa.String(20), nullable=False),
        sa.Column(
            "source_decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("decisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("idx_backlog_items_stage", "backlog_items", ["release_stage_id"])
    op.create_index("idx_backlog_items_project", "backlog_items", ["project_id"])
    op.create_index("idx_backlog_items_state", "backlog_items", ["state"])
    op.create_index(
        "idx_backlog_items_stage_order",
        "backlog_items",
        ["release_stage_id", "order_index"],
    )
    op.create_index("idx_backlog_items_section", "backlog_items", ["section_code"])

    # 6. backlog_item_premises — M:N BacklogItem ↔ Premise.
    op.create_table(
        "backlog_item_premises",
        sa.Column(
            "backlog_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("backlog_items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "premise_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("premises.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_backlog_item_premises_premise",
        "backlog_item_premises",
        ["premise_id"],
    )

    # 7. external_id_links — реестр соответствия с СОД (полиморфный).
    op.create_table(
        "external_id_links",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("object_type", _enum("external_id_object_type"), nullable=False),
        sa.Column("object_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source", _enum("external_id_source"), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("payload_version", sa.String(50), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("payload_hash", sa.String(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "uq_external_id_links_active",
        "external_id_links",
        ["source", "external_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_external_id_links_idempotency",
        "external_id_links",
        ["source", "idempotency_key"],
        unique=True,
    )
    op.create_index(
        "idx_external_id_links_object",
        "external_id_links",
        ["object_type", "object_id"],
    )
    op.create_index(
        "idx_external_id_links_external",
        "external_id_links",
        ["external_id"],
    )

    # 8. spine_call_log — каркас журнала вызовов спайна.
    op.create_table(
        "spine_call_log",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("contract", _enum("spine_contract"), nullable=False),
        sa.Column("direction", _enum("spine_direction"), nullable=False),
        sa.Column(
            "external_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("status", _enum("spine_call_status"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("payload_version", sa.String(50), nullable=True),
        sa.Column("http_status", sa.SmallInteger(), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_spine_call_log_external_ids",
        "spine_call_log",
        ["external_ids"],
        postgresql_using="gin",
    )
    op.create_index(
        "idx_spine_call_log_contract",
        "spine_call_log",
        ["contract", "created_at"],
    )
    op.create_index("idx_spine_call_log_status", "spine_call_log", ["status"])


def downgrade() -> None:
    # 1. Таблицы — в обратном порядке создания.
    op.drop_index("idx_spine_call_log_status", table_name="spine_call_log")
    op.drop_index("idx_spine_call_log_contract", table_name="spine_call_log")
    op.drop_index("idx_spine_call_log_external_ids", table_name="spine_call_log")
    op.drop_table("spine_call_log")

    op.drop_index(
        "idx_external_id_links_external", table_name="external_id_links"
    )
    op.drop_index("idx_external_id_links_object", table_name="external_id_links")
    op.drop_index(
        "uq_external_id_links_idempotency", table_name="external_id_links"
    )
    op.drop_index("uq_external_id_links_active", table_name="external_id_links")
    op.drop_table("external_id_links")

    op.drop_index(
        "idx_backlog_item_premises_premise", table_name="backlog_item_premises"
    )
    op.drop_table("backlog_item_premises")

    op.drop_index("idx_backlog_items_section", table_name="backlog_items")
    op.drop_index("idx_backlog_items_stage_order", table_name="backlog_items")
    op.drop_index("idx_backlog_items_state", table_name="backlog_items")
    op.drop_index("idx_backlog_items_project", table_name="backlog_items")
    op.drop_index("idx_backlog_items_stage", table_name="backlog_items")
    op.drop_table("backlog_items")

    op.drop_index(
        "idx_release_stage_milestones_planned",
        table_name="release_stage_milestones",
    )
    op.drop_index(
        "idx_release_stage_milestones_stage",
        table_name="release_stage_milestones",
    )
    op.drop_table("release_stage_milestones")

    op.drop_index(
        "idx_release_stage_results_result", table_name="release_stage_results"
    )
    op.drop_table("release_stage_results")

    op.drop_index("idx_release_stages_sections", table_name="release_stages")
    op.drop_index("idx_release_stages_stage", table_name="release_stages")
    op.drop_index("idx_release_stages_status", table_name="release_stages")
    op.drop_index("idx_release_stages_project", table_name="release_stages")
    op.drop_table("release_stages")

    # 2. Enum-типы — после таблиц.
    bind = op.get_bind()
    for name, values in reversed(NEW_ENUM_TYPES):
        postgresql.ENUM(*values, name=name).drop(bind, checkfirst=True)
