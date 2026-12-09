"""SQLAlchemy-реализация BacklogItemRepository (шаг 5.1)."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.backlog_item import BacklogItemModel
from backend.src.adapters.db.models.backlog_item_premise import (
    BacklogItemPremiseModel,
)
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.ports.repositories import BacklogItemRepository
from backend.src.domain.value_objects.enums import BacklogItemState


class SqlAlchemyBacklogItemRepository(BacklogItemRepository):
    """Репозиторий элементов состава работ на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, item_id: UUID) -> BacklogItem | None:
        model = await self._session.get(BacklogItemModel, item_id)
        if model is None:
            return None
        premise_ids = await self.premise_ids(item_id)
        return self._to_domain(model, premise_ids=premise_ids)

    async def list_by_stage(self, release_stage_id: UUID) -> list[BacklogItem]:
        stmt = (
            select(BacklogItemModel)
            .where(BacklogItemModel.release_stage_id == release_stage_id)
            .order_by(BacklogItemModel.order_index, BacklogItemModel.created_at)
        )
        result = await self._session.execute(stmt)
        models = result.scalars().all()
        items = []
        for model in models:
            premise_ids = await self.premise_ids(model.id)
            items.append(self._to_domain(model, premise_ids=premise_ids))
        return items

    async def save(self, item: BacklogItem) -> BacklogItem:
        model = self._to_model(item)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)

        # Синхронизация backlog_item_premises: DELETE + INSERT
        del_stmt = delete(BacklogItemPremiseModel).where(
            BacklogItemPremiseModel.backlog_item_id == merged.id
        )
        await self._session.execute(del_stmt)

        for premise_id in item.premise_ids or []:
            self._session.add(
                BacklogItemPremiseModel(
                    backlog_item_id=merged.id,
                    premise_id=premise_id,
                )
            )

        await self._session.flush()
        return await self.get(merged.id)

    async def premise_ids(self, item_id: UUID) -> list[UUID]:
        stmt = select(BacklogItemPremiseModel.premise_id).where(
            BacklogItemPremiseModel.backlog_item_id == item_id
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    # ---------- Mapping ----------

    def _to_domain(
        self,
        model: BacklogItemModel,
        premise_ids: list[UUID] | None = None,
    ) -> BacklogItem:
        return BacklogItem(
            id=model.id,
            project_id=model.project_id,
            release_stage_id=model.release_stage_id,
            formulation=model.formulation,
            estimate_norm_hours=model.estimate_norm_hours,
            priority=model.priority,
            order_index=model.order_index,
            state=BacklogItemState(model.state),
            section_code=model.section_code,
            source_decision_id=model.source_decision_id,
            premise_ids=premise_ids or [],
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: BacklogItem) -> BacklogItemModel:
        return BacklogItemModel(
            id=domain.id,
            project_id=domain.project_id,
            release_stage_id=domain.release_stage_id,
            formulation=domain.formulation,
            estimate_norm_hours=domain.estimate_norm_hours,
            priority=domain.priority,
            order_index=domain.order_index,
            state=domain.state.value,
            section_code=domain.section_code,
            source_decision_id=domain.source_decision_id,
        )
