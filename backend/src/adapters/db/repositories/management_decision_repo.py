"""SQLAlchemy-реализация ManagementDecisionRepository (шаг 5.2)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.management_decision import (
    ManagementDecisionModel,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.ports.repositories import ManagementDecisionRepository
from backend.src.domain.value_objects.enums import ManagementDecisionStatus


class SqlAlchemyManagementDecisionRepository(ManagementDecisionRepository):
    """Репозиторий решений со следом."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, decision_id: UUID) -> ManagementDecision | None:
        model = await self._session.get(ManagementDecisionModel, decision_id)
        return self._to_domain(model) if model is not None else None

    async def get_for_update(
        self, decision_id: UUID
    ) -> ManagementDecision | None:
        """SELECT ... FOR UPDATE по решению.

        `populate_existing=True` обязателен: решение могло быть уже загружено
        в identity map этим же запросом (например, проверка существования в
        роуте до вызова `send`). После ожидания блокировки строка в БД уже
        `sent`, и без перезаполнения атрибутов сервис увидел бы старый
        статус из identity map.
        """
        stmt = (
            select(ManagementDecisionModel)
            .where(ManagementDecisionModel.id == decision_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    async def list_by_project(self, project_id: UUID) -> list[ManagementDecision]:
        stmt = (
            select(ManagementDecisionModel)
            .where(ManagementDecisionModel.project_id == project_id)
            .order_by(ManagementDecisionModel.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[ManagementDecision]:
        stmt = (
            select(ManagementDecisionModel)
            .where(
                ManagementDecisionModel.release_stage_id == release_stage_id
            )
            .order_by(ManagementDecisionModel.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def list_by_status(
        self, status: ManagementDecisionStatus
    ) -> list[ManagementDecision]:
        stmt = select(ManagementDecisionModel).where(
            ManagementDecisionModel.status == status
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def save(self, decision: ManagementDecision) -> ManagementDecision:
        merged = await self._session.merge(self._to_model(decision))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ManagementDecisionModel) -> ManagementDecision:
        return ManagementDecision(
            id=model.id,
            project_id=model.project_id,
            release_stage_id=model.release_stage_id,
            formulation=model.formulation,
            rationale=model.rationale,
            basis=model.basis,
            basis_ref=model.basis_ref,
            status=model.status,
            created_by=model.created_by,
            approved_by=model.approved_by,
            approved_at=model.approved_at,
            sent_at=model.sent_at,
            implemented_at=model.implemented_at,
            verified_at=model.verified_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ManagementDecision) -> ManagementDecisionModel:
        return ManagementDecisionModel(
            id=domain.id,
            project_id=domain.project_id,
            release_stage_id=domain.release_stage_id,
            formulation=domain.formulation,
            rationale=domain.rationale,
            basis=domain.basis,
            basis_ref=domain.basis_ref,
            status=domain.status,
            created_by=domain.created_by,
            approved_by=domain.approved_by,
            approved_at=domain.approved_at,
            sent_at=domain.sent_at,
            implemented_at=domain.implemented_at,
            verified_at=domain.verified_at,
        )
