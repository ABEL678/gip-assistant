"""SQLAlchemy-реализация SpineCallLogRepository (шаг 5.1, фильтры 5.2)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.spine_call_log import SpineCallLogModel
from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.ports.repositories import SpineCallLogRepository
from backend.src.domain.value_objects.enums import SpineCallStatus, SpineContract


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

    async def list_recent(
        self,
        limit: int = 50,
        *,
        contract: SpineContract | None = None,
        external_id: str | None = None,
    ) -> list[SpineCallLog]:
        stmt = select(SpineCallLogModel)
        if contract is not None:
            stmt = stmt.where(SpineCallLogModel.contract == contract)
        if external_id is not None:
            # JSONB-вхождение: журнал хранит массив external_ids (без UUID).
            stmt = stmt.where(
                SpineCallLogModel.external_ids.contains([external_id])
            )
        stmt = stmt.order_by(SpineCallLogModel.created_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def last_ok(
        self,
        contract: SpineContract,
        external_id: str,
    ) -> SpineCallLog | None:
        stmt = (
            select(SpineCallLogModel)
            .where(
                SpineCallLogModel.contract == contract,
                SpineCallLogModel.status == SpineCallStatus.OK,
                SpineCallLogModel.external_ids.contains([external_id]),
            )
            .order_by(SpineCallLogModel.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: SpineCallLogModel) -> SpineCallLog:
        return SpineCallLog(
            id=model.id,
            contract=model.contract,
            direction=model.direction,
            status=model.status,
            external_ids=list(model.external_ids or []),
            duration_ms=model.duration_ms,
            error=model.error,
            response_body=(
                None
                if model.response_body is None
                else dict(model.response_body)
            ),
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
            contract=domain.contract,
            direction=domain.direction,
            status=domain.status,
            external_ids=list(domain.external_ids or []),
            duration_ms=domain.duration_ms,
            error=domain.error,
            response_body=(
                None
                if domain.response_body is None
                else dict(domain.response_body)
            ),
            payload_version=domain.payload_version,
            http_status=domain.http_status,
            request_id=domain.request_id,
        )
