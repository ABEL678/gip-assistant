"""add_agent_logs

Revision ID: 4a2e7c9f1b63
Revises: c5a7e2f18d34
Create Date: 2026-12-08

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4a2e7c9f1b63"
down_revision: str | None = "c5a7e2f18d34"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_logs",
        sa.Column(
            "id",
            sa.Uuid(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("agent_name", sa.String(100), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "result",
            sa.String(20),
            nullable=False,
            server_default="success",
        ),
        sa.Column("error", sa.String(2000), nullable=True),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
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

    op.create_index(
        "idx_agent_logs_project_created",
        "agent_logs",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_agent_logs_entity",
        "agent_logs",
        ["entity_type", "entity_id"],
    )
    op.create_index("idx_agent_logs_agent", "agent_logs", ["agent_name"])


def downgrade() -> None:
    op.drop_index("idx_agent_logs_agent", table_name="agent_logs")
    op.drop_index("idx_agent_logs_entity", table_name="agent_logs")
    op.drop_index("idx_agent_logs_project_created", table_name="agent_logs")
    op.drop_table("agent_logs")
