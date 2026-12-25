"""SQLAlchemy-реализация AgentToolAuditRepository (аудит инструментов GIP)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.agent_tool_audit import AgentToolAuditModel
from backend.src.domain.entities.agent_tool_audit import AgentToolAudit
from backend.src.domain.ports.agent_tool_audit import AgentToolAuditRepository


class SqlAlchemyAgentToolAuditRepository(AgentToolAuditRepository):
    """Append-only журнал вызовов инструментов GIP (`agent_tool_audit`)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: AgentToolAudit) -> AgentToolAudit:
        model = self._to_model(entry)
        self._session.add(model)
        await self._session.flush()
        return self._to_domain(model)

    async def find_by_idempotency_key(
        self, project_id: UUID, key_hash: str
    ) -> AgentToolAudit | None:
        stmt = select(AgentToolAuditModel).where(
            AgentToolAuditModel.project_id == project_id,
            AgentToolAuditModel.idempotency_key_hash == key_hash,
            AgentToolAuditModel.status == "ok",
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: AgentToolAuditModel) -> AgentToolAudit:
        return AgentToolAudit(
            project_id=model.project_id,
            tool=model.tool,
            operation=model.operation,
            status=model.status,
            actor=model.actor,
            token_jti=model.token_jti,
            scope=model.scope,
            approval_id=model.approval_id,
            idempotency_key_hash=model.idempotency_key_hash,
            request_hash=model.request_hash,
            entity_type=model.entity_type,
            entity_id=model.entity_id,
            error_code=model.error_code,
            details=model.details,
            response=model.response,
            id=model.id,
            created_at=model.created_at,
        )

    @staticmethod
    def _to_model(entry: AgentToolAudit) -> AgentToolAuditModel:
        return AgentToolAuditModel(
            id=entry.id,
            project_id=entry.project_id,
            tool=entry.tool,
            operation=entry.operation,
            status=entry.status,
            actor=entry.actor,
            token_jti=entry.token_jti,
            scope=entry.scope,
            approval_id=entry.approval_id,
            idempotency_key_hash=entry.idempotency_key_hash,
            request_hash=entry.request_hash,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            error_code=entry.error_code,
            details=entry.details,
            response=entry.response,
        )
