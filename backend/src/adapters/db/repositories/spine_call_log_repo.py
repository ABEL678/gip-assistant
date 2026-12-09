"""SQLAlchemy-реализация SpineCallLogRepository (шаг 5.1)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.spine_call_log import SpineCallLogModel
from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.ports.repositories import SpineCallLogRepository
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)


class SqlAlchemySpineCallLogRepository(SpineCallLogRepository):
    """Журнал вызовов спайна на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entry: SpineCallLog) -> SpineCallLog:
        model = self._to_model(entry)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def list_recent(self, limit: int = 50) -> list[SpineCallLog]:
        stmt = (
            select(SpineCallLogModel)
            .order_by(SpineCallLogModel.created_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: SpineCallLogModel) -> SpineCallLog:
        return SpineCallLog(
            id=model.id,
            contract=SpineContract(model.contract),
            direction=SpineDirection(model.direction),
            status=SpineCallStatus(model.status),
            external_ids=list(model.external_ids or []),
            duration_ms=model.duration_ms,
            error=model.error,
            payload_version=model.payload_version,
            http_status=model.http_status,
            request_id=model.request_id,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: SpineCallLog) -> SpineCallLogModel:
        return SpineCallLogModel(
            id=domain.id,
            contract=domain.contract.value,
            direction=domain.direction.value,
            status=domain.status.value,
            external_ids=list(domain.external_ids or []),
            duration_ms=domain.duration_ms,
            error=domain.error,
            payload_version=domain.payload_version,
            http_status=domain.http_status,
            request_id=domain.request_id,
        )
