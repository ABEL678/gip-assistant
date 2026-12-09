"""add spine up: stage_progress, presentation_outcomes, backlog_item_rfi_links

Шаг 5.3 (план `docs/tasks/5.3_plan.md`, ред. 5 — PULL). Ручная миграция
(не autogenerate): только additive-объекты.

upgrade:
1. 2 новых PG-типа: `increment_status`, `presentation_outcome_status`;
   additive-значение `proposed` в существующий `decision_state`
   (`ALTER TYPE … ADD VALUE IF NOT EXISTS`, решение владельца №4);
2. `stage_progress` (+ индексы, ключ идемпотентности);
3. `presentation_outcomes` (+ индексы, ключ идемпотентности);
4. `backlog_item_rfi_links` (+ UNIQUE-пара, индексы, FK на tasks).

Существующие таблицы 5.1/5.2 не меняются; существующие значения enum не
переименовываются.

Ограничение downgrade: значение `proposed` из PG-типа `decision_state`
**не удаляется** (PostgreSQL не поддерживает удаление значения enum);
докстринг фиксирует это как осознанное ограничение. Данные трёх таблиц при
downgrade теряются — это снимки приёма, источник истины в СОД
(Т3.6; ограничение — `TASKS.md` §4).

Revision ID: d5f6a7b8c9d0
Revises: c3d4e5f6a7b8
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5f6a7b8c9d0"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "increment_status",
        (
            "draft",
            "ready",
            "presented",
            "accepted",
            "accepted_with_remarks",
            "rejected",
        ),
    ),
    (
        "presentation_outcome_status",
        ("accepted", "accepted_with_remarks", "rejected"),
    ),
)


def _enum(name: str) -> postgresql.ENUM:
    """Ссылка на уже созданный тип (без повторного CREATE TYPE)."""
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def _existing_enum(name: str) -> postgresql.ENUM:
    """Ссылка на тип, созданный ранее (5.1/5.2): значения не пересоздаём."""
    return postgresql.ENUM(name=name, create_type=False)


def _ts_columns() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Новые enum-типы + additive-значение decision_state.
    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)
    op.execute(
        "ALTER TYPE decision_state ADD VALUE IF NOT EXISTS 'proposed'"
    )

    # 2. stage_progress (К3/К4, append-only снимки).
    op.create_table(
        "stage_progress",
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
        sa.Column("contract", _existing_enum("spine_contract"), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("increment_status", _enum("increment_status"), nullable=True),
        sa.Column(
            "status_changed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("norm_hours_accepted", sa.Numeric(10, 2), nullable=True),
        sa.Column("norm_hours_total", sa.Numeric(10, 2), nullable=True),
        sa.Column(
            "burnup",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "increments",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "backlog_item_external_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("forecast_acceptance_date", sa.Date(), nullable=True),
        sa.Column(
            "forecast_generated_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "plan_deviation_norm_hours", sa.Numeric(10, 2), nullable=True
        ),
        sa.Column("plan_deviation_days", sa.SmallInteger(), nullable=True),
        sa.Column(
            "source",
            _existing_enum("external_id_source"),
            nullable=False,
            server_default=sa.text("'sod'"),
        ),
        sa.Column("payload_version", sa.String(50), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=True),
        sa.Column(
            "raw",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        *_ts_columns(),
    )
    op.create_index(
        "uq_stage_progress_idempotency",
        "stage_progress",
        ["contract", "source", "external_id", "payload_version"],
        unique=True,
    )
    op.create_index(
        "idx_stage_progress_stage",
        "stage_progress",
        ["release_stage_id", "contract", "received_at"],
    )
    op.create_index(
        "idx_stage_progress_external",
        "stage_progress",
        ["release_stage_id", "external_id"],
    )
    op.create_index(
        "idx_stage_progress_forecast",
        "stage_progress",
        ["forecast_acceptance_date"],
    )

    # 3. presentation_outcomes (К5, append-only факты).
    op.create_table(
        "presentation_outcomes",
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
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column(
            "increment_external_id", sa.String(200), nullable=True
        ),
        sa.Column(
            "outcome", _enum("presentation_outcome_status"), nullable=False
        ),
        sa.Column("presented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "remarks",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "backlog_item_external_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "remark_actions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "source",
            _existing_enum("external_id_source"),
            nullable=False,
            server_default=sa.text("'sod'"),
        ),
        sa.Column("payload_version", sa.String(50), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=True),
        sa.Column(
            "raw",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        *_ts_columns(),
    )
    op.create_index(
        "uq_presentation_outcomes_idempotency",
        "presentation_outcomes",
        ["source", "external_id", "payload_version"],
        unique=True,
    )
    op.create_index(
        "idx_presentation_outcomes_stage",
        "presentation_outcomes",
        ["release_stage_id", "presented_at"],
    )
    op.create_index(
        "idx_presentation_outcomes_outcome",
        "presentation_outcomes",
        ["outcome"],
    )

    # 4. backlog_item_rfi_links (SLA-зависимость RFI ↔ элемент состава).
    op.create_table(
        "backlog_item_rfi_links",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "backlog_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("backlog_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "rfi_task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sla_type",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'response'"),
        ),
        sa.Column(
            "affects_forecast",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("impact_days", sa.SmallInteger(), nullable=True),
        *_ts_columns(),
        sa.UniqueConstraint(
            "backlog_item_id",
            "rfi_task_id",
            name="uq_backlog_item_rfi_links_pair",
        ),
    )
    op.create_index(
        "idx_backlog_item_rfi_links_item",
        "backlog_item_rfi_links",
        ["backlog_item_id"],
    )
    op.create_index(
        "idx_backlog_item_rfi_links_rfi",
        "backlog_item_rfi_links",
        ["rfi_task_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index(
        "idx_backlog_item_rfi_links_rfi",
        table_name="backlog_item_rfi_links",
    )
    op.drop_index(
        "idx_backlog_item_rfi_links_item",
        table_name="backlog_item_rfi_links",
    )
    op.drop_table("backlog_item_rfi_links")

    op.drop_index(
        "idx_presentation_outcomes_outcome",
        table_name="presentation_outcomes",
    )
    op.drop_index(
        "idx_presentation_outcomes_stage",
        table_name="presentation_outcomes",
    )
    op.drop_index(
        "uq_presentation_outcomes_idempotency",
        table_name="presentation_outcomes",
    )
    op.drop_table("presentation_outcomes")

    op.drop_index("idx_stage_progress_forecast", table_name="stage_progress")
    op.drop_index("idx_stage_progress_external", table_name="stage_progress")
    op.drop_index("idx_stage_progress_stage", table_name="stage_progress")
    op.drop_index(
        "uq_stage_progress_idempotency", table_name="stage_progress"
    )
    op.drop_table("stage_progress")

    # Значение `proposed` в decision_state НЕ удаляется (PG не умеет);
    # осознанное ограничение — докстринг модуля.
    for name, _values in NEW_ENUM_TYPES:
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
