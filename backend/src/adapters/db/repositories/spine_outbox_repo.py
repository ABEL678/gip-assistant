"""SQLAlchemy-реализация SpineOutboxRepository (шаг 5.2)."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.spine_outbox import SpineOutboxModel
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.ports.repositories import SpineOutboxRepository
from backend.src.domain.value_objects.enums import (
    SpineContract,
    SpineOutboxStatus,
)


class SqlAlchemySpineOutboxRepository(SpineOutboxRepository):
    """Очередь недоставленного на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_call_key(self, call_key: str) -> SpineOutboxEntry | None:
        stmt = select(SpineOutboxModel).where(
            SpineOutboxModel.call_key == call_key
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    async def add(self, entry: SpineOutboxEntry) -> SpineOutboxEntry:
        existing = await self.get_by_call_key(entry.call_key)
        if existing is not None:
            # pending/in_flight/sent/dead — дубль не создаётся; оживление
            # dead — только явным reset_dead (осознанное действие ГИПа).
            return existing
        try:
            async with self._session.begin_nested():
                merged = await self._session.merge(self._to_model(entry))
        except IntegrityError:
            existing = await self.get_by_call_key(entry.call_key)
            if existing is None:
                raise
            return existing
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def claim_due(self, limit: int = 10) -> list[SpineOutboxEntry]:
        now = datetime.now(UTC)
        stmt = (
            select(SpineOutboxModel)
            .where(
                SpineOutboxModel.status == SpineOutboxStatus.PENDING,
                or_(
                    SpineOutboxModel.next_attempt_at.is_(None),
                    SpineOutboxModel.next_attempt_at <= now,
                ),
            )
            .order_by(SpineOutboxModel.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self._session.execute(stmt)
        models = list(result.scalars().all())
        for model in models:
            model.status = SpineOutboxStatus.IN_FLIGHT
        await self._session.flush()
        for model in models:
            # onupdate=now() у updated_at помечает атрибут expired при UPDATE:
            # refresh — чтобы маппинг не делал ленивую подгрузку в sync-контексте.
            await self._session.refresh(model)
        return [self._to_domain(m) for m in models]

    async def mark_sent(self, outbox_id: UUID) -> None:
        await self._session.execute(
            update(SpineOutboxModel)
            .where(SpineOutboxModel.id == outbox_id)
            .values(
                status=SpineOutboxStatus.SENT,
                sent_at=datetime.now(UTC),
                last_error=None,
            )
        )
        await self._session.flush()

    async def mark_failed(
        self,
        outbox_id: UUID,
        *,
        error: str,
        http_status: int | None,
        next_attempt_at: datetime | None,
        dead: bool,
    ) -> None:
        await self._session.execute(
            update(SpineOutboxModel)
            .where(SpineOutboxModel.id == outbox_id)
            .values(
                status=(
                    SpineOutboxStatus.DEAD if dead else SpineOutboxStatus.PENDING
                ),
                attempts=SpineOutboxModel.attempts + 1,
                next_attempt_at=next_attempt_at,
                last_error=error,
                last_http_status=http_status,
            )
        )
        await self._session.flush()

    async def supersede_pending(
        self,
        contract: SpineContract,
        external_ids: list[str],
        keep_call_key: str,
        *,
        mode: str,
        decision_id: UUID | None,
    ) -> int:
        if not external_ids:
            return 0
        stmt = (
            update(SpineOutboxModel)
            .where(
                SpineOutboxModel.contract == contract,
                SpineOutboxModel.call_key != keep_call_key,
                SpineOutboxModel.mode == mode,
                SpineOutboxModel.status.in_(
                    [SpineOutboxStatus.PENDING, SpineOutboxStatus.IN_FLIGHT]
                ),
                or_(
                    *[
                        SpineOutboxModel.external_ids.contains([external_id])
                        for external_id in external_ids
                    ]
                ),
                (
                    SpineOutboxModel.management_decision_id.is_(None)
                    if decision_id is None
                    else SpineOutboxModel.management_decision_id == decision_id
                ),
            )
            .values(
                status=SpineOutboxStatus.DEAD,
                last_error=f"superseded by {keep_call_key}",
            )
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(result.rowcount or 0)

    async def reset_dead(self, call_key: str) -> bool:
        result = await self._session.execute(
            update(SpineOutboxModel)
            .where(
                SpineOutboxModel.call_key == call_key,
                SpineOutboxModel.status == SpineOutboxStatus.DEAD,
            )
            .values(
                status=SpineOutboxStatus.PENDING,
                attempts=0,
                next_attempt_at=None,
                last_error=None,
            )
        )
        await self._session.flush()
        return bool(result.rowcount)

    async def count_by_status(self) -> dict[str, int]:
        stmt = select(SpineOutboxModel.status, func.count()).group_by(
            SpineOutboxModel.status
        )
        result = await self._session.execute(stmt)
        counts = {
            (status.value if hasattr(status, "value") else str(status)): count
            for status, count in result.all()
        }
        # Health-панель ждёт все четыре ключа даже при пустой очереди.
        for status in SpineOutboxStatus:
            counts.setdefault(status.value, 0)
        return counts

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: SpineOutboxModel) -> SpineOutboxEntry:
        return SpineOutboxEntry(
            id=model.id,
            contract=model.contract,
            direction=model.direction,
            method=model.method,
            path=model.path,
            payload=dict(model.payload or {}),
            payload_version=model.payload_version,
            call_key=model.call_key,
            mode=model.mode,
            external_ids=list(model.external_ids or []),
            management_decision_id=model.management_decision_id,
            implementation_plan_id=model.implementation_plan_id,
            registry_updates=list(model.registry_updates or []),
            status=model.status,
            attempts=model.attempts,
            max_attempts=model.max_attempts,
            next_attempt_at=model.next_attempt_at,
            last_error=model.last_error,
            last_http_status=model.last_http_status,
            sent_at=model.sent_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: SpineOutboxEntry) -> SpineOutboxModel:
        return SpineOutboxModel(
            id=domain.id,
            contract=domain.contract,
            direction=domain.direction,
            method=domain.method,
            path=domain.path,
            payload=dict(domain.payload),
            payload_version=domain.payload_version,
            call_key=domain.call_key,
            mode=domain.mode,
            external_ids=list(domain.external_ids or []),
            management_decision_id=domain.management_decision_id,
            implementation_plan_id=domain.implementation_plan_id,
            registry_updates=list(domain.registry_updates or []),
            status=domain.status,
            attempts=domain.attempts,
            max_attempts=domain.max_attempts,
            next_attempt_at=domain.next_attempt_at,
            last_error=domain.last_error,
            last_http_status=domain.last_http_status,
            sent_at=domain.sent_at,
        )
