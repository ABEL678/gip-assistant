"""SQLAlchemy-реализация CorrectiveActionRepository (`corrective_actions`).

Пакет 2 плана методик. `save` — `session.merge()` по id (create + update одним
методом, правило проекта); коммит делает `get_db_session`.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.corrective_action import CorrectiveActionModel
from backend.src.domain.entities.corrective_action import CorrectiveAction
from backend.src.domain.ports.repositories import CorrectiveActionRepository
from backend.src.domain.value_objects.enums import CorrectiveActionState


class SqlAlchemyCorrectiveActionRepository(CorrectiveActionRepository):
    """Корректирующие действия на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, action_id: UUID) -> CorrectiveAction | None:
        model = await self._session.get(CorrectiveActionModel, action_id)
        if model is None:
            return None
        return self._to_domain(model)

    async def list_by_project(
        self, project_id: UUID
    ) -> list[CorrectiveAction]:
        stmt = (
            select(CorrectiveActionModel)
            .where(CorrectiveActionModel.project_id == project_id)
            .order_by(
                CorrectiveActionModel.created_at, CorrectiveActionModel.id
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def list_by_release_stage(
        self, release_stage_id: UUID
    ) -> list[CorrectiveAction]:
        stmt = (
            select(CorrectiveActionModel)
            .where(CorrectiveActionModel.release_stage_id == release_stage_id)
            .order_by(
                CorrectiveActionModel.created_at, CorrectiveActionModel.id
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def list_by_root_cause(
        self, node_id: UUID
    ) -> list[CorrectiveAction]:
        stmt = (
            select(CorrectiveActionModel)
            .where(CorrectiveActionModel.root_cause_node_id == node_id)
            .order_by(
                CorrectiveActionModel.created_at, CorrectiveActionModel.id
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def save(self, action: CorrectiveAction) -> CorrectiveAction:
        model = await self._session.merge(self._to_model(action))
        await self._session.flush()
        return self._to_domain(model)

    # ---------- Mapping ----------

    @staticmethod
    def _to_model(action: CorrectiveAction) -> CorrectiveActionModel:
        return CorrectiveActionModel(
            id=action.id,
            project_id=action.project_id,
            root_cause_node_id=action.root_cause_node_id,
            release_stage_id=action.release_stage_id,
            formulation=action.formulation,
            state=action.state,
            linked_goal_id=action.linked_goal_id,
            linked_task_id=action.linked_task_id,
            created_by=action.created_by,
        )

    @staticmethod
    def _to_domain(model: CorrectiveActionModel) -> CorrectiveAction:
        return CorrectiveAction(
            id=model.id,
            project_id=model.project_id,
            root_cause_node_id=model.root_cause_node_id,
            release_stage_id=model.release_stage_id,
            formulation=model.formulation,
            state=CorrectiveActionState(model.state),
            linked_goal_id=model.linked_goal_id,
            linked_task_id=model.linked_task_id,
            created_by=model.created_by,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
