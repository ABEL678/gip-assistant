"""G-B03/G-B04: MCP-субъекты, реестры токенов и durable-журнал Tool.

Создаются:
* `mcp_service_subjects` — проектно-привязанные сервисные субъекты (профиль
  `agent_rfi`, владелец-человек, организация, scopes, статус/отзыв);
* `mcp_agent_tokens` — реестр agent-токенов по `jti` (срок, отзыв);
* `gateway_service_tokens` — реестр служебных токенов gateway→backend;
* `tool_call_logs` — append-only журнал вызовов MCP Tool (без ПД/секретов).

PostgreSQL enum-типы: `mcp_subject_status`, `tool_call_decision`,
`tool_call_status`. Downgrade удаляет индексы, таблицы и типы — обратима.

Revision ID: c8d1e2f3a4b5
Revises: b7c1d2e3f4a5
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c8d1e2f3a4b5"
down_revision: str | Sequence[str] | None = "b7c1d2e3f4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SUBJECT_STATUS = sa.Enum(
    "active", "revoked", name="mcp_subject_status", create_type=False
)
_TOOL_DECISION = sa.Enum(
    "allowed", "denied", name="tool_call_decision", create_type=False
)
_TOOL_STATUS = sa.Enum(
    "allowed", "success", "denied", "error", name="tool_call_status", create_type=False
)


def _create_enum(name: str, values: tuple[str, ...]) -> None:
    joined = ", ".join(f"'{value}'" for value in values)
    op.execute(
        f"""
        DO $$ BEGIN
            CREATE TYPE {name} AS ENUM ({joined});
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )


def upgrade() -> None:
    _create_enum("mcp_subject_status", ("active", "revoked"))
    _create_enum("tool_call_decision", ("allowed", "denied"))
    _create_enum(
        "tool_call_status", ("allowed", "success", "denied", "error")
    )

    op.create_table(
        "mcp_service_subjects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "profile",
            sa.String(length=50),
            nullable=False,
            server_default=sa.text("'agent_rfi'"),
        ),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "status",
            _SUBJECT_STATUS,
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(length=255), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_mcp_service_subjects_name"),
        sa.CheckConstraint(
            "profile IN ('agent_rfi')",
            name="ck_mcp_service_subjects_profile_valid",
        ),
    )
    op.create_index(
        "ix_mcp_service_subjects_project_id",
        "mcp_service_subjects",
        ["project_id"],
    )
    op.create_index(
        "ix_mcp_service_subjects_owner_user_id",
        "mcp_service_subjects",
        ["owner_user_id"],
    )

    op.create_table(
        "mcp_agent_tokens",
        sa.Column("jti", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["mcp_service_subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["issued_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index(
        "ix_mcp_agent_tokens_subject_id", "mcp_agent_tokens", ["subject_id"]
    )
    op.create_index(
        "ix_mcp_agent_tokens_expires_at", "mcp_agent_tokens", ["expires_at"]
    )

    op.create_table(
        "gateway_service_tokens",
        sa.Column("jti", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "subject",
            sa.String(length=100),
            nullable=False,
            server_default=sa.text("'gip-mcp-gateway'"),
        ),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["issued_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index(
        "ix_gateway_service_tokens_expires_at",
        "gateway_service_tokens",
        ["expires_at"],
    )

    op.create_table(
        "tool_call_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("subject_name", sa.String(length=100), nullable=True),
        sa.Column("token_jti", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("profile", sa.String(length=50), nullable=True),
        sa.Column("tool", sa.String(length=100), nullable=False),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("required_scope", sa.String(length=64), nullable=True),
        sa.Column("decision", _TOOL_DECISION, nullable=False),
        sa.Column("status", _TOOL_STATUS, nullable=False),
        sa.Column(
            "duration_ms",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "argument_bytes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("argument_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "argument_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "duration_ms >= 0", name="ck_tool_call_logs_duration_nonneg"
        ),
        sa.CheckConstraint(
            "argument_bytes >= 0", name="ck_tool_call_logs_arg_bytes_nonneg"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_tool_call_logs_project_created",
        "tool_call_logs",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_tool_call_logs_subject_created",
        "tool_call_logs",
        ["subject_id", "created_at"],
    )
    op.create_index(
        "idx_tool_call_logs_tool_created", "tool_call_logs", ["tool", "created_at"]
    )
    op.create_index(
        "idx_tool_call_logs_correlation", "tool_call_logs", ["correlation_id"]
    )
    op.create_index("idx_tool_call_logs_created", "tool_call_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("idx_tool_call_logs_created", table_name="tool_call_logs")
    op.drop_index("idx_tool_call_logs_correlation", table_name="tool_call_logs")
    op.drop_index("idx_tool_call_logs_tool_created", table_name="tool_call_logs")
    op.drop_index("idx_tool_call_logs_subject_created", table_name="tool_call_logs")
    op.drop_index("idx_tool_call_logs_project_created", table_name="tool_call_logs")
    op.drop_table("tool_call_logs")
    op.drop_index(
        "ix_gateway_service_tokens_expires_at", table_name="gateway_service_tokens"
    )
    op.drop_table("gateway_service_tokens")
    op.drop_index("ix_mcp_agent_tokens_expires_at", table_name="mcp_agent_tokens")
    op.drop_index("ix_mcp_agent_tokens_subject_id", table_name="mcp_agent_tokens")
    op.drop_table("mcp_agent_tokens")
    op.drop_index(
        "ix_mcp_service_subjects_owner_user_id", table_name="mcp_service_subjects"
    )
    op.drop_index(
        "ix_mcp_service_subjects_project_id", table_name="mcp_service_subjects"
    )
    op.drop_table("mcp_service_subjects")
    op.execute("DROP TYPE IF EXISTS tool_call_status")
    op.execute("DROP TYPE IF EXISTS tool_call_decision")
    op.execute("DROP TYPE IF EXISTS mcp_subject_status")
