"""SQLAlchemy-реализация RootCauseRepository (таблица `root_cause_nodes`).

Пакет 2 плана методик. `save` — `session.merge()` по id (create + update
одним методом, правило проекта); коммит делает `get_db_session`. Дерево
адресуется фактом-источником `(source_type, source_id, source_key)`;
`source_key` сравнивается как `IS NULL` для узлов без ключа замечания.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.root_cause import RootCauseNodeModel
from backend.src.domain.entities.root_cause import RootCauseNode
from backend.src.domain.ports.repositories import RootCauseRepository
from backend.src.domain.value_objects.enums import CauseSourceType


class SqlAlchemyRootCauseRepository(RootCauseRepository):
    """Узлы дерева причин на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, node_id: UUID) -> RootCauseNode | None:
        model = await self._session.get(RootCauseNodeModel, node_id)
        if model is None:
            return None
        return self._to_domain(model)

    async def list_by_source(
        self,
        project_id: UUID,
        source_type: CauseSourceType,
        source_id: UUID,
        source_key: str | None = None,
    ) -> list[RootCauseNode]:
        stmt = select(RootCauseNodeModel).where(
            RootCauseNodeModel.project_id == project_id,
            RootCauseNodeModel.source_type == source_type,
            RootCauseNodeModel.source_id == source_id,
        )
        if source_key is None:
            stmt = stmt.where(RootCauseNodeModel.source_key.is_(None))
        else:
            stmt = stmt.where(RootCauseNodeModel.source_key == source_key)
        stmt = stmt.order_by(
            RootCauseNodeModel.depth,
            RootCauseNodeModel.created_at,
            RootCauseNodeModel.id,
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def list_by_project(self, project_id: UUID) -> list[RootCauseNode]:
        stmt = (
            select(RootCauseNodeModel)
            .where(RootCauseNodeModel.project_id == project_id)
            .order_by(
                RootCauseNodeModel.source_type,
                RootCauseNodeModel.source_id,
                RootCauseNodeModel.depth,
                RootCauseNodeModel.created_at,
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def save(self, node: RootCauseNode) -> RootCauseNode:
        model = await self._session.merge(self._to_model(node))
        await self._session.flush()
        return self._to_domain(model)

    # ---------- Mapping ----------

    @staticmethod
    def _to_model(node: RootCauseNode) -> RootCauseNodeModel:
        return RootCauseNodeModel(
            id=node.id,
            project_id=node.project_id,
            source_type=node.source_type,
            source_id=node.source_id,
            source_key=node.source_key,
            parent_id=node.parent_id,
            text=node.text,
            category=node.category,
            is_root_cause=node.is_root_cause,
            depth=node.depth,
            created_by=node.created_by,
        )

    @staticmethod
    def _to_domain(model: RootCauseNodeModel) -> RootCauseNode:
        return RootCauseNode(
            id=model.id,
            project_id=model.project_id,
            source_type=CauseSourceType(model.source_type),
            source_id=model.source_id,
            source_key=model.source_key,
            parent_id=model.parent_id,
            text=model.text,
            category=model.category,
            is_root_cause=model.is_root_cause,
            depth=model.depth,
            created_by=model.created_by,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
