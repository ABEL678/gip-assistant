"""add llm_call_log table (T16, R1)

Журнал вызовов LLM: только метаданные (без промптов, ответов и ключей),
append-only. Тип `llm_call_outcome` создаётся здесь; `llm_provider` и
`data_security_level` уже существуют (create_type=False).

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8f9a0b1c2d3"
down_revision: str | None = "d7e8f9a0b1c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE llm_call_outcome AS ENUM ('ok', 'refused', 'error');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.create_table(
        "llm_call_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "provider",
            sa.Enum(
                "qwen",
                "openai_compatible",
                "mock",
                name="llm_provider",
                create_type=False,
            ),
            nullable=True,
        ),
        sa.Column("model_name", sa.String(length=100), nullable=True),
        sa.Column(
            "sensitivity",
            sa.Enum(
                "green",
                "yellow",
                "red",
                name="data_security_level",
                create_type=False,
            ),
            nullable=True,
        ),
        sa.Column(
            "outcome",
            sa.Enum(
                "ok",
                "refused",
                "error",
                name="llm_call_outcome",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=64), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_llm_call_log_created_at", "llm_call_log", ["created_at", "id"]
    )
    op.create_index(
        "idx_llm_call_log_project_created",
        "llm_call_log",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_llm_call_log_outcome_created",
        "llm_call_log",
        ["outcome", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("llm_call_log")
    op.execute("DROP TYPE IF EXISTS llm_call_outcome")
