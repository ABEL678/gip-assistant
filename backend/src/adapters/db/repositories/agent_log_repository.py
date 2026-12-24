"""SQLAlchemy-реализация AgentLogRepository (6.12e)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.agent_log import AgentLogModel
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.ports.repositories import AgentLogRepository


class SqlAlchemyAgentLogRepository(AgentLogRepository):
    """Журнал агентов на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        model = self._to_model(entry)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def list_recent(
        self,
        *,
        project_id: UUID | None = None,
        organization_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        stmt = select(AgentLogModel)
        if project_id is not None:
            stmt = stmt.where(AgentLogModel.project_id == project_id)
        if organization_id is not None:
            # G-B07: «глобальный» журнал (без project_id) для не-администратора
            # сужается до проектов его организации; записи без проекта
            # (project_id IS NULL) в организацию не входят и не показываются.
            stmt = stmt.join(
                ProjectModel,
                ProjectModel.id == AgentLogModel.project_id,
            ).where(ProjectModel.organization_id == organization_id)
        stmt = stmt.order_by(AgentLogModel.created_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: AgentLogModel) -> AgentLogEntry:
        return AgentLogEntry(
            action=model.action,
            agent_name=model.agent_name,
            actor_user_id=model.actor_user_id,
            project_id=model.project_id,
            entity_type=model.entity_type,
            entity_id=model.entity_id,
            result=model.result,
            error=model.error,
            evidence=model.evidence,
            id=model.id,
            created_at=model.created_at,
        )

    @staticmethod
    def _to_model(entry: AgentLogEntry) -> AgentLogModel:
        return AgentLogModel(
            id=entry.id,
            agent_name=entry.agent_name,
            actor_user_id=entry.actor_user_id,
            project_id=entry.project_id,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            result=entry.result,
            error=entry.error,
            evidence=entry.evidence,
        )
