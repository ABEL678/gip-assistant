"""SQLAlchemy-реализация BacklogItemRfiLinkRepository (шаг 5.3)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.backlog_item import BacklogItemModel
from backend.src.adapters.db.models.backlog_item_rfi_link import (
    BacklogItemRfiLinkModel,
)
from backend.src.domain.entities.backlog_item_rfi_link import BacklogItemRfiLink
from backend.src.domain.ports.repositories import BacklogItemRfiLinkRepository


class SqlAlchemyBacklogItemRfiLinkRepository(BacklogItemRfiLinkRepository):
    """SLA-зависимости «элемент состава ↔ RFI» на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, link: BacklogItemRfiLink) -> BacklogItemRfiLink:
        merged = await self._session.merge(self._to_model(link))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def get(self, link_id: UUID) -> BacklogItemRfiLink | None:
        model = await self._session.get(BacklogItemRfiLinkModel, link_id)
        return self._to_domain(model) if model is not None else None

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[BacklogItemRfiLink]:
        stmt = (
            select(BacklogItemRfiLinkModel)
            .join(
                BacklogItemModel,
                BacklogItemModel.id == BacklogItemRfiLinkModel.backlog_item_id,
            )
            .where(BacklogItemModel.release_stage_id == release_stage_id)
            .order_by(BacklogItemRfiLinkModel.created_at)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def get_by_pair(
        self, backlog_item_id: UUID, rfi_task_id: UUID
    ) -> BacklogItemRfiLink | None:
        stmt = (
            select(BacklogItemRfiLinkModel)
            .where(
                BacklogItemRfiLinkModel.backlog_item_id == backlog_item_id,
                BacklogItemRfiLinkModel.rfi_task_id == rfi_task_id,
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: BacklogItemRfiLinkModel) -> BacklogItemRfiLink:
        return BacklogItemRfiLink(
            id=model.id,
            backlog_item_id=model.backlog_item_id,
            rfi_task_id=model.rfi_task_id,
            sla_type=model.sla_type,
            affects_forecast=model.affects_forecast,
            impact_days=model.impact_days,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: BacklogItemRfiLink) -> BacklogItemRfiLinkModel:
        return BacklogItemRfiLinkModel(
            id=domain.id,
            backlog_item_id=domain.backlog_item_id,
            rfi_task_id=domain.rfi_task_id,
            sla_type=domain.sla_type,
            affects_forecast=domain.affects_forecast,
            impact_days=domain.impact_days,
        )
