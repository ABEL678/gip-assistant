"""Порты репозиториев контура MCP-безопасности (G-B03/G-B04)."""

from abc import ABC, abstractmethod
from uuid import UUID

from backend.src.domain.entities.mcp_security import (
    GatewayServiceToken,
    McpAgentToken,
    McpServiceSubject,
)
from backend.src.domain.entities.tool_call_log import ToolCallLog


class McpServiceSubjectRepository(ABC):
    """Реестр проектно-привязанных сервисных субъектов."""

    @abstractmethod
    async def get_by_id(self, subject_id: UUID) -> McpServiceSubject | None: ...

    @abstractmethod
    async def get_by_name(self, name: str) -> McpServiceSubject | None: ...

    @abstractmethod
    async def save(self, subject: McpServiceSubject) -> McpServiceSubject: ...


class McpAgentTokenRepository(ABC):
    """Реестр agent-токенов (jti, срок, отзыв)."""

    @abstractmethod
    async def get_by_jti(self, jti: UUID) -> McpAgentToken | None: ...

    @abstractmethod
    async def add(self, token: McpAgentToken) -> McpAgentToken: ...

    @abstractmethod
    async def revoke(self, jti: UUID) -> bool: ...

    @abstractmethod
    async def revoke_by_subject(self, subject_id: UUID) -> int: ...


class GatewayServiceTokenRepository(ABC):
    """Реестр служебных токенов gateway→backend."""

    @abstractmethod
    async def get_by_jti(self, jti: UUID) -> GatewayServiceToken | None: ...

    @abstractmethod
    async def add(self, token: GatewayServiceToken) -> GatewayServiceToken: ...

    @abstractmethod
    async def revoke(self, jti: UUID) -> bool: ...


class ToolCallLogRepository(ABC):
    """Append-only журнал вызовов MCP Tool."""

    @abstractmethod
    async def add(self, entry: ToolCallLog) -> ToolCallLog:
        """Дописать запись (INSERT, без merge)."""

    @abstractmethod
    async def list_by_project(
        self, project_id: UUID, *, limit: int = 100
    ) -> list[ToolCallLog]:
        """Последние записи проекта (для проверки/будущего чтения)."""
