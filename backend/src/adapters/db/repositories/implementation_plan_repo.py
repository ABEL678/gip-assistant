"""SQLAlchemy-реализация ImplementationPlanRepository (шаг 5.2)."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.implementation_plan import (
    ImplementationPlanItemModel,
    ImplementationPlanModel,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.ports.repositories import ImplementationPlanRepository
from backend.src.domain.value_objects.enums import ImplementationPlanStatus

_ACTIVE_STATUSES = (
    ImplementationPlanStatus.DRAFT,
    ImplementationPlanStatus.READY,
    ImplementationPlanStatus.SENT,
)


class SqlAlchemyImplementationPlanRepository(ImplementationPlanRepository):
    """Репозиторий реализационных планов решения."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, plan_id: UUID) -> ImplementationPlan | None:
        model = await self._session.get(ImplementationPlanModel, plan_id)
        if model is None:
            return None
        items = await self.list_items(plan_id)
        return self._to_domain(model, items=items)

    async def get_for_update(
        self, plan_id: UUID
    ) -> ImplementationPlan | None:
        """SELECT ... FOR UPDATE по плану с перечитыванием строк.

        `populate_existing=True` обязателен: план/строки могли быть уже
        загружены этим запросом до ожидания блокировки решения, и без
        перезаполнения сервис увидел бы старый статус/состав.
        """
        stmt = (
            select(ImplementationPlanModel)
            .where(ImplementationPlanModel.id == plan_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        items = await self.list_items(plan_id)
        return self._to_domain(model, items=items)

    async def list_by_decision(
        self, decision_id: UUID
    ) -> list[ImplementationPlan]:
        stmt = (
            select(ImplementationPlanModel)
            .where(
                ImplementationPlanModel.management_decision_id == decision_id
            )
            .order_by(ImplementationPlanModel.version.desc())
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        plans: list[ImplementationPlan] = []
        for model in result.scalars().all():
            items = await self.list_items(model.id)
            plans.append(self._to_domain(model, items=items))
        return plans

    async def active_for_decision(
        self, decision_id: UUID
    ) -> ImplementationPlan | None:
        stmt = (
            select(ImplementationPlanModel)
            .where(
                ImplementationPlanModel.management_decision_id == decision_id,
                ImplementationPlanModel.status.in_(_ACTIVE_STATUSES),
            )
            .order_by(ImplementationPlanModel.version.desc())
            .limit(1)
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        items = await self.list_items(model.id)
        return self._to_domain(model, items=items)

    async def save(self, plan: ImplementationPlan) -> ImplementationPlan:
        merged = await self._session.merge(self._to_model(plan))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def save_item(
        self, item: ImplementationPlanItem
    ) -> ImplementationPlanItem:
        merged = await self._session.merge(self._to_item_model(item))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_item_domain(merged)

    async def list_items(self, plan_id: UUID) -> list[ImplementationPlanItem]:
        stmt = (
            select(ImplementationPlanItemModel)
            .where(ImplementationPlanItemModel.implementation_plan_id == plan_id)
            .order_by(
                ImplementationPlanItemModel.order_index,
                ImplementationPlanItemModel.created_at,
            )
            # Строки читаются после блокировки решения: возвращаем свежие
            # значения, даже если модель уже лежала в identity map.
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        return [self._to_item_domain(m) for m in result.scalars().all()]

    async def get_item(
        self, item_id: UUID
    ) -> ImplementationPlanItem | None:
        model = await self._session.get(ImplementationPlanItemModel, item_id)
        return self._to_item_domain(model) if model is not None else None

    async def get_item_for_update(
        self, item_id: UUID
    ) -> ImplementationPlanItem | None:
        stmt = (
            select(ImplementationPlanItemModel)
            .where(ImplementationPlanItemModel.id == item_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_item_domain(model) if model is not None else None

    async def delete_item(self, item_id: UUID) -> None:
        await self._session.execute(
            delete(ImplementationPlanItemModel).where(
                ImplementationPlanItemModel.id == item_id
            )
        )
        await self._session.flush()

    async def delete_items(self, plan_id: UUID) -> None:
        await self._session.execute(
            delete(ImplementationPlanItemModel).where(
                ImplementationPlanItemModel.implementation_plan_id == plan_id
            )
        )
        await self._session.flush()

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(
        model: ImplementationPlanModel,
        *,
        items: list[ImplementationPlanItem] | None = None,
    ) -> ImplementationPlan:
        return ImplementationPlan(
            id=model.id,
            management_decision_id=model.management_decision_id,
            version=model.version,
            status=model.status,
            payload_version=model.payload_version,
            sent_at=model.sent_at,
            last_error=model.last_error,
            items=items or [],
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ImplementationPlan) -> ImplementationPlanModel:
        return ImplementationPlanModel(
            id=domain.id,
            management_decision_id=domain.management_decision_id,
            version=domain.version,
            status=domain.status,
            payload_version=domain.payload_version,
            sent_at=domain.sent_at,
            last_error=domain.last_error,
        )

    @staticmethod
    def _to_item_domain(model: ImplementationPlanItemModel) -> ImplementationPlanItem:
        return ImplementationPlanItem(
            id=model.id,
            implementation_plan_id=model.implementation_plan_id,
            backlog_item_id=model.backlog_item_id,
            plan_start_date=model.plan_start_date,
            plan_end_date=model.plan_end_date,
            man_hours=model.man_hours,
            dod_criteria=list(model.dod_criteria or []),
            priority=model.priority,
            order_index=model.order_index,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_item_model(domain: ImplementationPlanItem) -> ImplementationPlanItemModel:
        return ImplementationPlanItemModel(
            id=domain.id,
            implementation_plan_id=domain.implementation_plan_id,
            backlog_item_id=domain.backlog_item_id,
            plan_start_date=domain.plan_start_date,
            plan_end_date=domain.plan_end_date,
            man_hours=domain.man_hours,
            dod_criteria=list(domain.dod_criteria or []),
            priority=domain.priority,
            order_index=domain.order_index,
        )
