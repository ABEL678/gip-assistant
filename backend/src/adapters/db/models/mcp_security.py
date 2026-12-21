"""Модели MCP-безопасности (G-B03/G-B04): субъекты, токены, журнал Tool."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.mcp_security import (
    McpSubjectStatus,
    ToolCallDecision,
    ToolCallStatus,
)

_SUBJECT_STATUS_ENUM = Enum(
    McpSubjectStatus,
    name="mcp_subject_status",
    create_type=False,
    values_callable=lambda e: [x.value for x in e],
)
_TOOL_DECISION_ENUM = Enum(
    ToolCallDecision,
    name="tool_call_decision",
    create_type=False,
    values_callable=lambda e: [x.value for x in e],
)
_TOOL_STATUS_ENUM = Enum(
    ToolCallStatus,
    name="tool_call_status",
    create_type=False,
    values_callable=lambda e: [x.value for x in e],
)


class McpServiceSubjectModel(Base, TimestampMixin):
    """Проектно-привязанный сервисный субъект MCP."""

    __tablename__ = "mcp_service_subjects"
    __table_args__ = (
        UniqueConstraint("name", name="uq_mcp_service_subjects_name"),
        Index("ix_mcp_service_subjects_project_id", "project_id"),
        Index("ix_mcp_service_subjects_owner_user_id", "owner_user_id"),
        CheckConstraint(
            "profile IN ('agent_rfi')",
            name="ck_mcp_service_subjects_profile_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    profile: Mapped[str] = mapped_column(
        String(50), nullable=False, default="agent_rfi"
    )
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    status: Mapped[McpSubjectStatus] = mapped_column(
        _SUBJECT_STATUS_ENUM,
        nullable=False,
        default=McpSubjectStatus.ACTIVE,
        server_default=text("'active'"),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revocation_reason: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class McpAgentTokenModel(Base):
    """Реестр agent-токенов (jti, срок, отзыв)."""

    __tablename__ = "mcp_agent_tokens"
    __table_args__ = (
        Index("ix_mcp_agent_tokens_subject_id", "subject_id"),
        Index("ix_mcp_agent_tokens_expires_at", "expires_at"),
    )

    jti: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mcp_service_subjects.id", ondelete="CASCADE"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    issued_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GatewayServiceTokenModel(Base):
    """Реестр служебных токенов gateway→backend (jti, срок, отзыв)."""

    __tablename__ = "gateway_service_tokens"
    __table_args__ = (
        Index("ix_gateway_service_tokens_expires_at", "expires_at"),
    )

    jti: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    subject: Mapped[str] = mapped_column(
        String(100), nullable=False, default="gip-mcp-gateway"
    )
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    issued_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ToolCallLogModel(Base):
    """Append-only журнал вызовов MCP Tool (без ПД/секретов)."""

    __tablename__ = "tool_call_logs"
    __table_args__ = (
        Index("idx_tool_call_logs_project_created", "project_id", "created_at"),
        Index("idx_tool_call_logs_subject_created", "subject_id", "created_at"),
        Index("idx_tool_call_logs_tool_created", "tool", "created_at"),
        Index("idx_tool_call_logs_correlation", "correlation_id"),
        Index("idx_tool_call_logs_created", "created_at"),
        CheckConstraint("duration_ms >= 0", name="ck_tool_call_logs_duration_nonneg"),
        CheckConstraint(
            "argument_bytes >= 0", name="ck_tool_call_logs_arg_bytes_nonneg"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    subject_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    token_jti: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    profile: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tool: Mapped[str] = mapped_column(String(100), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    required_scope: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision: Mapped[ToolCallDecision] = mapped_column(
        _TOOL_DECISION_ENUM, nullable=False
    )
    status: Mapped[ToolCallStatus] = mapped_column(
        _TOOL_STATUS_ENUM, nullable=False
    )
    duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    argument_bytes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    argument_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    argument_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
