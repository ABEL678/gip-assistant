"""Аудит сервисных инструментов GIP (`agent_tool_audit`, задачи 4.1–4.2).

Таблица append-only: кто (сервисный субъект/`token_jti`), что (инструмент,
операция, сущность), проект, `approval_id`, SHA-256 ключа идемпотентности,
статус, код ошибки, снимок ответа. Уникальность `(project_id,
idempotency_key_hash)` где ключ задан — однократное выполнение пишущего
вызова при повторе `Idempotency-Key`. Обратима (drop table/index).

Revision ID: b1c2d3e4f5a6
Revises: e0b7c1d2a3f4
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: str | Sequence[str] | None = "e0b7c1d2a3f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_tool_audit",
        sa.Column(
            "id",
            sa.Uuid(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tool", sa.String(100), nullable=False),
        sa.Column("operation", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("actor", sa.String(100), nullable=False),
        sa.Column("token_jti", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("scope", sa.String(64), nullable=True),
        sa.Column("approval_id", sa.String(200), nullable=True),
        sa.Column("idempotency_key_hash", sa.String(64), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "response",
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
        "idx_agent_tool_audit_project_created",
        "agent_tool_audit",
        ["project_id", "created_at"],
    )
    op.create_index(
        "uq_agent_tool_audit_idem",
        "agent_tool_audit",
        ["project_id", "idempotency_key_hash"],
        unique=True,
        postgresql_where=sa.text("idempotency_key_hash IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_agent_tool_audit_idem", table_name="agent_tool_audit")
    op.drop_index(
        "idx_agent_tool_audit_project_created", table_name="agent_tool_audit"
    )
    op.drop_table("agent_tool_audit")
