"""SQLAlchemy-реализация SectionExecutorPlanRepository.

Решение адресуется парой «этап + раздел» (`uq_section_executor_plans_stage_section`).
`save` — `session.merge()` по id (правило проекта: create + update одним
методом); история пишется отдельной вставкой в той же транзакции, поэтому
решение и его история не могут разойтись.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.section_executor_plan import (
    SectionExecutorPlanModel,
)
from backend.src.adapters.db.models.section_executor_plan_history import (
    SectionExecutorPlanHistoryModel,
)
from backend.src.domain.entities.section_executor_plan import (
    SectionExecutorPlan,
    SectionExecutorPlanHistory,
)
from backend.src.domain.ports.repositories import SectionExecutorPlanRepository


class SqlAlchemySectionExecutorPlanRepository(SectionExecutorPlanRepository):
    """Решения руководителей разделов на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(
        self,
        release_stage_id: UUID,
        project_section_id: UUID,
    ) -> SectionExecutorPlan | None:
        stmt = select(SectionExecutorPlanModel).where(
            SectionExecutorPlanModel.release_stage_id == release_stage_id,
            SectionExecutorPlanModel.project_section_id == project_section_id,
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return None if model is None else self._to_domain(model)

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[SectionExecutorPlan]:
        stmt = (
            select(SectionExecutorPlanModel)
            .where(SectionExecutorPlanModel.release_stage_id == release_stage_id)
            .order_by(SectionExecutorPlanModel.section_code)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def save(self, plan: SectionExecutorPlan) -> SectionExecutorPlan:
        model = SectionExecutorPlanModel(
            id=plan.id,
            project_id=plan.project_id,
            release_stage_id=plan.release_stage_id,
            project_section_id=plan.project_section_id,
            section_code=plan.section_code,
            norm_hours_volume=plan.norm_hours_volume,
            required_executors=plan.required_executors,
            own_hours=plan.own_hours,
            subcontract_hours=plan.subcontract_hours,
            decided_by=plan.decided_by,
        )
        if plan.id is None:
            self._session.add(model)
            await self._session.flush()
        else:
            model = await self._session.merge(model)
            await self._session.flush()
        return self._to_domain(model)

    async def add_history(self, entry: SectionExecutorPlanHistory) -> None:
        self._session.add(
            SectionExecutorPlanHistoryModel(
                plan_id=entry.plan_id,
                action=entry.action,
                old_own_hours=entry.old_own_hours,
                old_subcontract_hours=entry.old_subcontract_hours,
                new_own_hours=entry.new_own_hours,
                new_subcontract_hours=entry.new_subcontract_hours,
                norm_hours_volume=entry.norm_hours_volume,
                changed_by=entry.changed_by,
            )
        )
        await self._session.flush()

    async def list_history(
        self, plan_id: UUID
    ) -> list[SectionExecutorPlanHistory]:
        stmt = (
            select(SectionExecutorPlanHistoryModel)
            .where(SectionExecutorPlanHistoryModel.plan_id == plan_id)
            .order_by(
                SectionExecutorPlanHistoryModel.changed_at,
                SectionExecutorPlanHistoryModel.id,
            )
        )
        result = await self._session.execute(stmt)
        return [
            SectionExecutorPlanHistory(
                id=model.id,
                plan_id=model.plan_id,
                action=model.action,
                old_own_hours=model.old_own_hours,
                old_subcontract_hours=model.old_subcontract_hours,
                new_own_hours=model.new_own_hours,
                new_subcontract_hours=model.new_subcontract_hours,
                norm_hours_volume=model.norm_hours_volume,
                changed_by=model.changed_by,
                changed_at=model.changed_at,
            )
            for model in result.scalars().all()
        ]

    @staticmethod
    def _to_domain(model: SectionExecutorPlanModel) -> SectionExecutorPlan:
        return SectionExecutorPlan(
            id=model.id,
            project_id=model.project_id,
            release_stage_id=model.release_stage_id,
            project_section_id=model.project_section_id,
            section_code=model.section_code,
            norm_hours_volume=model.norm_hours_volume,
            required_executors=model.required_executors,
            own_hours=model.own_hours,
            subcontract_hours=model.subcontract_hours,
            decided_by=model.decided_by,
            decided_at=model.decided_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
