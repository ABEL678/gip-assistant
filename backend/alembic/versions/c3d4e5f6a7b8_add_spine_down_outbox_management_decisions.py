"""add spine down: outbox, management decisions, implementation plans

Шаг 5.2 (план `docs/tasks/5.2_plan.md`, ред. 4).

Только additive-объекты:
- 5 новых PG-типов: `decision_type`, `management_decision_status`,
  `management_decision_basis`, `implementation_plan_status`,
  `spine_outbox_status`;
- 4 новые таблицы: `management_decisions`, `implementation_plans`,
  `implementation_plan_items`, `spine_outbox`;
- 3 additive-колонки существующих таблиц: `decisions.decision_type`,
  `release_stages.spine_external_id`,
  `release_stage_milestones.spine_external_id`;
- `uq_external_id_links_idempotency` становится частичным
  (`WHERE is_active`) — возврат payload к прежней версии после supersede.

Существующие значения enum (`decision_state`, `revision_decision_type`,
типы 5.1) НЕ переименовываются и не изменяются.

Ограничение downgrade: восстановление непартиального индекса невозможно,
если в реестре есть две строки с одинаковым `(source, idempotency_key)` —
тогда поднимается RuntimeError с диагностикой (данные не портим).
Downgrade проверяется на чистой dev-БД.

Revision ID: c3d4e5f6a7b8
Revises: 8f3c1a7d2b64
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "8f3c1a7d2b64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("decision_type", ("decision", "presentation", "retrospective")),
    (
        "management_decision_status",
        ("proposed", "approved", "sent", "implemented", "verified"),
    ),
    ("management_decision_basis", ("bi_slice", "rule", "llm_proposal")),
    ("implementation_plan_status", ("draft", "ready", "sent", "failed")),
    ("spine_outbox_status", ("pending", "in_flight", "sent", "dead")),
)


def _enum(name: str) -> postgresql.ENUM:
    """Ссылка на уже созданный тип (без повторного CREATE TYPE)."""
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def _existing_enum(name: str) -> postgresql.ENUM:
    """Ссылка на тип, созданный ранее (5.1): значение не пересоздаём."""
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

    # 1. Новые enum-типы.
    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # 2. decisions.decision_type (additive, существующие строки — 'decision').
    op.add_column(
        "decisions",
        sa.Column(
            "decision_type",
            _enum("decision_type"),
            nullable=False,
            server_default=sa.text("'decision'"),
        ),
    )

    # 3. Стабильные идентификаторы обмена К2 (additive, nullable).
    op.add_column(
        "release_stages",
        sa.Column("spine_external_id", sa.String(200), nullable=True),
    )
    op.create_index(
        "uq_release_stages_spine_external_id",
        "release_stages",
        ["spine_external_id"],
        unique=True,
        postgresql_where=sa.text("spine_external_id IS NOT NULL"),
    )
    op.add_column(
        "release_stage_milestones",
        sa.Column("spine_external_id", sa.String(200), nullable=True),
    )
    op.create_index(
        "uq_release_stage_milestones_spine_external_id",
        "release_stage_milestones",
        ["spine_external_id"],
        unique=True,
        postgresql_where=sa.text("spine_external_id IS NOT NULL"),
    )

    # 4. Частичный UNIQUE ключа идемпотентности реестра (только активные).
    op.drop_index("uq_external_id_links_idempotency", table_name="external_id_links")
    op.create_index(
        "uq_external_id_links_idempotency",
        "external_id_links",
        ["source", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    # 5. management_decisions.
    op.create_table(
        "management_decisions",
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
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("basis", _enum("management_decision_basis"), nullable=False),
        sa.Column("basis_ref", sa.String(300), nullable=True),
        sa.Column(
            "status",
            _enum("management_decision_status"),
            nullable=False,
            server_default=sa.text("'proposed'"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "approved_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("implemented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_columns(),
    )
    op.create_index(
        "idx_management_decisions_project",
        "management_decisions",
        ["project_id"],
    )
    op.create_index(
        "idx_management_decisions_stage",
        "management_decisions",
        ["release_stage_id"],
    )
    op.create_index(
        "idx_management_decisions_status",
        "management_decisions",
        ["status"],
    )

    # 6. implementation_plans.
    op.create_table(
        "implementation_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "management_decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("management_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "version", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
        sa.Column(
            "status",
            _enum("implementation_plan_status"),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("payload_version", sa.String(50), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        *_ts_columns(),
        sa.UniqueConstraint(
            "management_decision_id",
            "version",
            name="uq_implementation_plans_decision_version",
        ),
    )
    op.create_index(
        "idx_implementation_plans_decision",
        "implementation_plans",
        ["management_decision_id"],
    )

    # 7. implementation_plan_items.
    op.create_table(
        "implementation_plan_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "implementation_plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("implementation_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "backlog_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("backlog_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("plan_start_date", sa.Date(), nullable=False),
        sa.Column("plan_end_date", sa.Date(), nullable=False),
        sa.Column("man_hours", sa.Numeric(10, 2), nullable=False),
        sa.Column("priority", sa.SmallInteger(), nullable=True),
        sa.Column(
            "dod_criteria",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "order_index",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        *_ts_columns(),
        sa.UniqueConstraint(
            "implementation_plan_id",
            "backlog_item_id",
            name="uq_implementation_plan_items_plan_item",
        ),
    )
    op.create_index(
        "idx_implementation_plan_items_plan",
        "implementation_plan_items",
        ["implementation_plan_id"],
    )
    op.create_index(
        "idx_implementation_plan_items_item",
        "implementation_plan_items",
        ["backlog_item_id"],
    )

    # 8. spine_outbox (после decisions/plans — FK).
    op.create_table(
        "spine_outbox",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("contract", _existing_enum("spine_contract"), nullable=False),
        sa.Column(
            "direction",
            _existing_enum("spine_direction"),
            nullable=False,
            server_default=sa.text("'to_sod'"),
        ),
        sa.Column(
            "method",
            sa.String(10),
            nullable=False,
            server_default=sa.text("'POST'"),
        ),
        sa.Column("path", sa.String(500), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("payload_version", sa.String(50), nullable=False),
        sa.Column("call_key", sa.String(200), nullable=False),
        sa.Column(
            "mode",
            sa.String(10),
            nullable=False,
            server_default=sa.text("'all'"),
        ),
        sa.Column(
            "external_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "management_decision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("management_decisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "implementation_plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("implementation_plans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "registry_updates",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "status",
            _enum("spine_outbox_status"),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "attempts",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("5"),
        ),
        sa.Column(
            "next_attempt_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_http_status", sa.SmallInteger(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_columns(),
    )
    op.create_index(
        "uq_spine_outbox_call_key",
        "spine_outbox",
        ["call_key"],
        unique=True,
    )
    op.create_index(
        "idx_spine_outbox_due",
        "spine_outbox",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "idx_spine_outbox_contract",
        "spine_outbox",
        ["contract", "created_at"],
    )
    op.create_index(
        "idx_spine_outbox_external_ids",
        "spine_outbox",
        ["external_ids"],
        postgresql_using="gin",
    )
    op.create_index(
        "idx_spine_outbox_decision",
        "spine_outbox",
        ["management_decision_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()

    # Pre-check: непартиальный индекс требует уникальности всех строк.
    duplicates = bind.execute(
        sa.text(
            "SELECT source, idempotency_key, count(*) AS n "
            "FROM external_id_links "
            "GROUP BY source, idempotency_key HAVING count(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicates is not None:
        raise RuntimeError(
            "downgrade невозможен: в external_id_links есть дубли "
            f"(source={duplicates[0]}, idempotency_key={duplicates[1]}, "
            f"count={duplicates[2]}); требуется ручная очистка истории"
        )

    op.drop_table("spine_outbox")
    op.drop_table("implementation_plan_items")
    op.drop_table("implementation_plans")
    op.drop_table("management_decisions")

    op.drop_index("uq_external_id_links_idempotency", table_name="external_id_links")
    op.create_index(
        "uq_external_id_links_idempotency",
        "external_id_links",
        ["source", "idempotency_key"],
        unique=True,
    )

    op.drop_index(
        "uq_release_stage_milestones_spine_external_id",
        table_name="release_stage_milestones",
    )
    op.drop_column("release_stage_milestones", "spine_external_id")
    op.drop_index(
        "uq_release_stages_spine_external_id", table_name="release_stages"
    )
    op.drop_column("release_stages", "spine_external_id")
    op.drop_column("decisions", "decision_type")

    for name, _values in NEW_ENUM_TYPES:
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
