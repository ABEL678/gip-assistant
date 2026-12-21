"""In-memory репозитории для unit-тестов MCP-безопасности (G-B03/G-B04)."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from backend.src.domain.entities.mcp_security import (
    GatewayServiceToken,
    McpAgentToken,
    McpServiceSubject,
)
from backend.src.domain.entities.tool_call_log import ToolCallLog
from backend.src.domain.value_objects.mcp_security import McpSubjectStatus


class FakeSubjectRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, McpServiceSubject] = {}

    async def get_by_id(self, subject_id: UUID) -> McpServiceSubject | None:
        return self.items.get(subject_id)

    async def get_by_name(self, name: str) -> McpServiceSubject | None:
        return next((s for s in self.items.values() if s.name == name), None)

    async def save(self, subject: McpServiceSubject) -> McpServiceSubject:
        if subject.created_at is None:
            subject.created_at = datetime.now(UTC)
        self.items[subject.id] = subject
        return subject


class FakeAgentTokenRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, McpAgentToken] = {}

    async def get_by_jti(self, jti: UUID) -> McpAgentToken | None:
        return self.items.get(jti)

    async def add(self, token: McpAgentToken) -> McpAgentToken:
        self.items[token.jti] = token
        return token

    async def revoke(self, jti: UUID) -> bool:
        token = self.items.get(jti)
        if token is None or token.revoked_at is not None:
            return False
        token.revoked_at = datetime.now(UTC)
        return True

    async def revoke_by_subject(self, subject_id: UUID) -> int:
        count = 0
        for token in self.items.values():
            if token.subject_id == subject_id and token.revoked_at is None:
                token.revoked_at = datetime.now(UTC)
                count += 1
        return count


class FakeServiceTokenRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, GatewayServiceToken] = {}

    async def get_by_jti(self, jti: UUID) -> GatewayServiceToken | None:
        return self.items.get(jti)

    async def add(self, token: GatewayServiceToken) -> GatewayServiceToken:
        self.items[token.jti] = token
        return token

    async def revoke(self, jti: UUID) -> bool:
        token = self.items.get(jti)
        if token is None or token.revoked_at is not None:
            return False
        token.revoked_at = datetime.now(UTC)
        return True


class FakeToolCallRepo:
    def __init__(self) -> None:
        self.entries: list[ToolCallLog] = []

    async def add(self, entry: ToolCallLog) -> ToolCallLog:
        if entry.created_at is None:
            entry.created_at = datetime.now(UTC)
        self.entries.append(entry)
        return entry

    async def list_by_project(
        self, project_id: UUID, *, limit: int = 100
    ) -> list[ToolCallLog]:
        return [e for e in self.entries if e.project_id == project_id][:limit]


class FakeProjectRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, object] = {}

    async def get_by_id(self, project_id: UUID):
        return self.items.get(project_id)

    async def get_by_code(self, code: str):
        return None

    async def get_all(self, limit: int = 100, offset: int = 0):
        return list(self.items.values())


class FakeUserRepo:
    def __init__(self) -> None:
        self.items: dict[UUID, object] = {}

    async def get_by_id(self, user_id: UUID):
        return self.items.get(user_id)


class FakeMemberRepo:
    def __init__(self) -> None:
        self.items: dict[tuple[UUID, UUID], object] = {}

    async def get_by_project_and_user(self, project_id: UUID, user_id: UUID):
        return self.items.get((project_id, user_id))


def make_subject(
    *,
    project_id: UUID,
    owner_user_id: UUID,
    organization_id: UUID | None = None,
    profile: str = "agent_rfi",
    scopes: list[str] | None = None,
    name: str | None = None,
    subject_id: UUID | None = None,
) -> McpServiceSubject:
    return McpServiceSubject(
        id=subject_id or uuid4(),
        name=name or f"agent-{uuid4().hex[:8]}",
        project_id=project_id,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        profile=profile,
        scopes=list(
            scopes
            if scopes is not None
            else ["rfi:read", "rfi:write", "agentlog:read", "agentlog:write"]
        ),
    )


def mark_revoked(subject: McpServiceSubject) -> None:
    subject.status = McpSubjectStatus.REVOKED
    subject.revoked_at = datetime.now(UTC)
    subject.revocation_reason = "test revoke"
