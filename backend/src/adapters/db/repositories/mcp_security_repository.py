"""SQLAlchemy-репозитории контура MCP-безопасности (G-B03/G-B04)."""

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.mcp_security import (
    GatewayServiceTokenModel,
    McpAgentTokenModel,
    McpServiceSubjectModel,
    ToolCallLogModel,
)
from backend.src.domain.entities.mcp_security import (
    GatewayServiceToken,
    McpAgentToken,
    McpServiceSubject,
)
from backend.src.domain.entities.tool_call_log import ToolCallLog
from backend.src.domain.ports.mcp_security import (
    GatewayServiceTokenRepository,
    McpAgentTokenRepository,
    McpServiceSubjectRepository,
    ToolCallLogRepository,
)
from backend.src.domain.value_objects.mcp_security import (
    McpSubjectStatus,
    ToolCallDecision,
    ToolCallStatus,
)


class SqlAlchemyMcpServiceSubjectRepository(McpServiceSubjectRepository):
    """Реестр сервисных субъектов MCP."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, subject_id: UUID) -> McpServiceSubject | None:
        model = await self._session.get(McpServiceSubjectModel, subject_id)
        return self._to_domain(model) if model is not None else None

    async def get_by_name(self, name: str) -> McpServiceSubject | None:
        stmt = select(McpServiceSubjectModel).where(
            McpServiceSubjectModel.name == name
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    async def save(self, subject: McpServiceSubject) -> McpServiceSubject:
        model = McpServiceSubjectModel(
            id=subject.id,
            name=subject.name,
            project_id=subject.project_id,
            organization_id=subject.organization_id,
            owner_user_id=subject.owner_user_id,
            profile=subject.profile,
            scopes=list(subject.scopes),
            status=subject.status.value,
            revoked_at=subject.revoked_at,
            revocation_reason=subject.revocation_reason,
            created_by_user_id=subject.created_by_user_id,
        )
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    @staticmethod
    def _to_domain(model: McpServiceSubjectModel) -> McpServiceSubject:
        return McpServiceSubject(
            id=model.id,
            name=model.name,
            project_id=model.project_id,
            organization_id=model.organization_id,
            owner_user_id=model.owner_user_id,
            profile=model.profile,
            scopes=list(model.scopes or []),
            status=McpSubjectStatus(model.status),
            revoked_at=model.revoked_at,
            revocation_reason=model.revocation_reason,
            created_by_user_id=model.created_by_user_id,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )


class SqlAlchemyMcpAgentTokenRepository(McpAgentTokenRepository):
    """Реестр agent-токенов (jti)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_jti(self, jti: UUID) -> McpAgentToken | None:
        model = await self._session.get(McpAgentTokenModel, jti)
        return self._to_domain(model) if model is not None else None

    async def add(self, token: McpAgentToken) -> McpAgentToken:
        model = McpAgentTokenModel(
            jti=token.jti,
            subject_id=token.subject_id,
            expires_at=token.expires_at,
            revoked_at=token.revoked_at,
            issued_by_user_id=token.issued_by_user_id,
        )
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)
        return self._to_domain(model)

    async def revoke(self, jti: UUID) -> bool:
        stmt = (
            update(McpAgentTokenModel)
            .where(
                McpAgentTokenModel.jti == jti,
                McpAgentTokenModel.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return bool(result.rowcount)

    async def revoke_by_subject(self, subject_id: UUID) -> int:
        stmt = (
            update(McpAgentTokenModel)
            .where(
                McpAgentTokenModel.subject_id == subject_id,
                McpAgentTokenModel.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(result.rowcount or 0)

    @staticmethod
    def _to_domain(model: McpAgentTokenModel) -> McpAgentToken:
        return McpAgentToken(
            jti=model.jti,
            subject_id=model.subject_id,
            expires_at=model.expires_at,
            revoked_at=model.revoked_at,
            issued_by_user_id=model.issued_by_user_id,
            created_at=model.created_at,
        )


class SqlAlchemyGatewayServiceTokenRepository(GatewayServiceTokenRepository):
    """Реестр служебных токенов gateway→backend (jti)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_jti(self, jti: UUID) -> GatewayServiceToken | None:
        model = await self._session.get(GatewayServiceTokenModel, jti)
        return self._to_domain(model) if model is not None else None

    async def add(self, token: GatewayServiceToken) -> GatewayServiceToken:
        model = GatewayServiceTokenModel(
            jti=token.jti,
            subject=token.subject,
            scopes=list(token.scopes),
            expires_at=token.expires_at,
            revoked_at=token.revoked_at,
            issued_by_user_id=token.issued_by_user_id,
        )
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)
        return self._to_domain(model)

    async def revoke(self, jti: UUID) -> bool:
        stmt = (
            update(GatewayServiceTokenModel)
            .where(
                GatewayServiceTokenModel.jti == jti,
                GatewayServiceTokenModel.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return bool(result.rowcount)

    @staticmethod
    def _to_domain(model: GatewayServiceTokenModel) -> GatewayServiceToken:
        return GatewayServiceToken(
            jti=model.jti,
            subject=model.subject,
            scopes=list(model.scopes or []),
            expires_at=model.expires_at,
            revoked_at=model.revoked_at,
            issued_by_user_id=model.issued_by_user_id,
            created_at=model.created_at,
        )


class SqlAlchemyToolCallLogRepository(ToolCallLogRepository):
    """Append-only журнал вызовов MCP Tool."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: ToolCallLog) -> ToolCallLog:
        model = ToolCallLogModel(
            id=entry.id,
            request_id=entry.request_id,
            correlation_id=entry.correlation_id,
            subject_id=entry.subject_id,
            subject_name=entry.subject_name,
            token_jti=entry.token_jti,
            project_id=entry.project_id,
            profile=entry.profile,
            tool=entry.tool,
            scopes=list(entry.scopes),
            required_scope=entry.required_scope,
            decision=entry.decision.value,
            status=entry.status.value,
            duration_ms=entry.duration_ms,
            argument_bytes=entry.argument_bytes,
            argument_hash=entry.argument_hash,
            argument_summary=entry.argument_summary,
            error_code=entry.error_code,
            reason=entry.reason,
        )
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)
        return self._to_domain(model)

    async def list_by_project(
        self, project_id: UUID, *, limit: int = 100
    ) -> list[ToolCallLog]:
        stmt = (
            select(ToolCallLogModel)
            .where(ToolCallLogModel.project_id == project_id)
            .order_by(
                ToolCallLogModel.created_at.desc(), ToolCallLogModel.id.desc()
            )
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    @staticmethod
    def _to_domain(model: ToolCallLogModel) -> ToolCallLog:
        return ToolCallLog(
            id=model.id,
            request_id=model.request_id,
            correlation_id=model.correlation_id,
            subject_id=model.subject_id,
            subject_name=model.subject_name,
            token_jti=model.token_jti,
            project_id=model.project_id,
            profile=model.profile,
            tool=model.tool,
            scopes=list(model.scopes or []),
            required_scope=model.required_scope,
            decision=ToolCallDecision(model.decision),
            status=ToolCallStatus(model.status),
            duration_ms=model.duration_ms,
            argument_bytes=model.argument_bytes,
            argument_hash=model.argument_hash,
            argument_summary=model.argument_summary,
            error_code=model.error_code,
            reason=model.reason,
            created_at=model.created_at,
        )
