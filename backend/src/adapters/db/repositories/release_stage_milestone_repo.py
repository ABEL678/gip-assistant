"""SQLAlchemy-реализация ReleaseStageMilestoneRepository (шаг 5.2)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.release_stage_milestone import (
    ReleaseStageMilestoneModel,
)
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.ports.repositories import ReleaseStageMilestoneRepository


class SqlAlchemyReleaseStageMilestoneRepository(ReleaseStageMilestoneRepository):
    """Репозиторий вех релиз-этапа."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, milestone_id: UUID) -> ReleaseStageMilestone | None:
        model = await self._session.get(ReleaseStageMilestoneModel, milestone_id)
        return self._to_domain(model) if model is not None else None

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[ReleaseStageMilestone]:
        stmt = (
            select(ReleaseStageMilestoneModel)
            .where(
                ReleaseStageMilestoneModel.release_stage_id == release_stage_id
            )
            .order_by(
                ReleaseStageMilestoneModel.planned_date,
                ReleaseStageMilestoneModel.created_at,
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def save(
        self, milestone: ReleaseStageMilestone
    ) -> ReleaseStageMilestone:
        merged = await self._session.merge(self._to_model(milestone))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ReleaseStageMilestoneModel) -> ReleaseStageMilestone:
        return ReleaseStageMilestone(
            id=model.id,
            release_stage_id=model.release_stage_id,
            formulation=model.formulation,
            milestone_type=model.milestone_type,
            planned_date=model.planned_date,
            actual_date=model.actual_date,
            spine_external_id=model.spine_external_id,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ReleaseStageMilestone) -> ReleaseStageMilestoneModel:
        return ReleaseStageMilestoneModel(
            id=domain.id,
            release_stage_id=domain.release_stage_id,
            formulation=domain.formulation,
            milestone_type=domain.milestone_type,
            planned_date=domain.planned_date,
            actual_date=domain.actual_date,
            spine_external_id=domain.spine_external_id,
        )
