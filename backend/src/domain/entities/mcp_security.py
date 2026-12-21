"""Доменные сущности контура MCP-безопасности (G-B03, FR-8/FR-21/И7).

Субъект — проектно-привязанный сервис (профиль `agent_rfi`). Владелец —
человек, чьё фактическое членство и полномочия в проекте проверяются на
каждый запрос. Токены хранятся только реестром jti (не самим JWT).
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.mcp_security import McpSubjectStatus


@dataclass
class McpServiceSubject:
    """Управляемый сервисный субъект, привязанный к проекту и владельцу."""

    name: str
    project_id: UUID
    owner_user_id: UUID
    profile: str = "agent_rfi"
    scopes: list[str] = field(default_factory=list)
    organization_id: UUID | None = None
    status: McpSubjectStatus = McpSubjectStatus.ACTIVE
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    created_by_user_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class McpAgentToken:
    """Реестровая запись agent-токена (jti)."""

    jti: UUID
    subject_id: UUID
    expires_at: datetime
    revoked_at: datetime | None = None
    issued_by_user_id: UUID | None = None
    created_at: datetime | None = None


@dataclass
class GatewayServiceToken:
    """Реестровая запись служебного токена gateway→backend (jti)."""

    jti: UUID
    expires_at: datetime
    subject: str = "gip-mcp-gateway"
    scopes: list[str] = field(default_factory=lambda: ["gateway:proxy", "audit:write"])
    revoked_at: datetime | None = None
    issued_by_user_id: UUID | None = None
    created_at: datetime | None = None
