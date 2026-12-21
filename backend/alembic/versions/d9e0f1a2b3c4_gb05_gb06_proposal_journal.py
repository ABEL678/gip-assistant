"""G-B05/G-B06: журнал решений, предложения эскалации RFI, след утверждения

Новое (аддитивно, обратимо):
* PostgreSQL enum `rfi_escalation_proposal_status` ('proposed','confirmed',
  'rejected');
* таблица `rfi_escalation_proposals` — предложения эскалации просроченных RFI
  (детерминированное правило агента RFI, без изменения `rfi_state`);
* таблица `decision_journal` — единый append-only журнал решений/предложений
  (approve_from_proposal / reject_proposal / propose_escalation /
  confirm_escalation / reject_escalation / status_transition);
* колонки следа «утверждено из предложения» (`source_proposal_id`,
  `proposal_approved_by`, `proposal_approved_at`) в `goals`, `decisions`,
  `tasks`.

Downgrade удаляет колонки/таблицы/тип — миграция обратима.

Revision ID: d9e0f1a2b3c4
Revises: c8d1e2f3a4b5 (ветка интеграции волны 0: линейная цепочка
             b7c1d2e3f4a5 -> c8d1e2f3a4b5 -> d9e0f1a2b3c4)
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d9e0f1a2b3c4"
down_revision: str | Sequence[str] | None = "c8d1e2f3a4b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROPOSAL_STATUS_ENUM = sa.Enum(
    "proposed",
    "confirmed",
    "rejected",
    name="rfi_escalation_proposal_status",
    create_type=False,
)

_TRACE_TABLES = ("goals", "decisions", "tasks")


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE rfi_escalation_proposal_status AS ENUM
                ('proposed', 'confirmed', 'rejected');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )

    op.create_table(
        "rfi_escalation_proposals",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "status",
            _PROPOSAL_STATUS_ENUM,
            nullable=False,
            server_default=sa.text("'proposed'"),
        ),
        sa.Column(
            "items", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decided_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "outcome", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_rfi_escalation_proposals_project_created",
        "rfi_escalation_proposals",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_rfi_escalation_proposals_status",
        "rfi_escalation_proposals",
        ["status"],
    )

    op.create_table(
        "decision_journal",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column(
            "entity_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column(
            "proposal_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_role", sa.String(length=30), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("from_status", sa.String(length=50), nullable=True),
        sa.Column("to_status", sa.String(length=50), nullable=True),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_decision_journal_project_created",
        "decision_journal",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_decision_journal_entity",
        "decision_journal",
        ["entity_type", "entity_id"],
    )
    op.create_index(
        "idx_decision_journal_proposal", "decision_journal", ["proposal_id"]
    )
    op.create_index(
        "idx_decision_journal_action", "decision_journal", ["action"]
    )

    for table in _TRACE_TABLES:
        op.add_column(
            table,
            sa.Column(
                "source_proposal_id",
                postgresql.UUID(as_uuid=True),
                nullable=True,
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "proposal_approved_by",
                postgresql.UUID(as_uuid=True),
                nullable=True,
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "proposal_approved_at",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
        )
        op.create_foreign_key(
            f"fk_{table}_proposal_approved_by_users",
            table,
            "users",
            ["proposal_approved_by"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    for table in reversed(_TRACE_TABLES):
        op.drop_constraint(
            f"fk_{table}_proposal_approved_by_users", table, type_="foreignkey"
        )
        op.drop_column(table, "proposal_approved_at")
        op.drop_column(table, "proposal_approved_by")
        op.drop_column(table, "source_proposal_id")

    op.drop_index(
        "idx_decision_journal_action", table_name="decision_journal"
    )
    op.drop_index(
        "idx_decision_journal_proposal", table_name="decision_journal"
    )
    op.drop_index(
        "idx_decision_journal_entity", table_name="decision_journal"
    )
    op.drop_index(
        "idx_decision_journal_project_created", table_name="decision_journal"
    )
    op.drop_table("decision_journal")

    op.drop_index(
        "idx_rfi_escalation_proposals_status",
        table_name="rfi_escalation_proposals",
    )
    op.drop_index(
        "idx_rfi_escalation_proposals_project_created",
        table_name="rfi_escalation_proposals",
    )
    op.drop_table("rfi_escalation_proposals")
    op.execute("DROP TYPE IF EXISTS rfi_escalation_proposal_status")
