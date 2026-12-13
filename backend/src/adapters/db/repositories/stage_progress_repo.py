"""SQLAlchemy-реализация StageProgressRepository (шаг 5.3).

Append-only снимки К3/К4: вставка идемпотентна на уровне БД
(`ON CONFLICT DO NOTHING` по `uq_stage_progress_idempotency`).
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.stage_progress import StageProgressModel
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.ports.repositories import StageProgressRepository
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    SpineContract,
)

_IDEMPOTENCY_COLUMNS = (
    "contract",
    "source",
    "external_id",
    "payload_version",
)


class SqlAlchemyStageProgressRepository(StageProgressRepository):
    """Снимки фактов К3/К4 на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_if_absent(self, entry: StageProgress) -> bool:
        stmt = (
            pg_insert(StageProgressModel)
            .values(**self._to_row(entry))
            .on_conflict_do_nothing(
                index_elements=list(_IDEMPOTENCY_COLUMNS)
            )
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return bool(result.rowcount)

    async def list_by_stage(
        self,
        release_stage_id: UUID,
        *,
        contract: SpineContract | None = None,
    ) -> list[StageProgress]:
        stmt = select(StageProgressModel).where(
            StageProgressModel.release_stage_id == release_stage_id
        )
        if contract is not None:
            stmt = stmt.where(StageProgressModel.contract == contract)
        stmt = stmt.order_by(
            StageProgressModel.received_at, StageProgressModel.created_at
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def latest_version(
        self,
        release_stage_id: UUID,
        contract: SpineContract,
        external_id: str,
    ) -> str | None:
        stmt = (
            select(StageProgressModel.payload_version)
            .where(
                StageProgressModel.release_stage_id == release_stage_id,
                StageProgressModel.contract == contract,
                StageProgressModel.external_id == external_id,
            )
            .order_by(
                StageProgressModel.received_at.desc(),
                StageProgressModel.created_at.desc(),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def exists(
        self,
        contract: SpineContract,
        source: ExternalIdSource,
        external_id: str,
        payload_version: str,
    ) -> bool:
        stmt = (
            select(StageProgressModel.id)
            .where(
                StageProgressModel.contract == contract,
                StageProgressModel.source == source,
                StageProgressModel.external_id == external_id,
                StageProgressModel.payload_version == payload_version,
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    # ---------- Mapping ----------

    @staticmethod
    def _to_row(domain: StageProgress) -> dict:
        return {
            "id": domain.id,
            "release_stage_id": domain.release_stage_id,
            "contract": domain.contract,
            "external_id": domain.external_id,
            "increment_status": domain.increment_status,
            "status_changed_at": domain.status_changed_at,
            "norm_hours_accepted": domain.norm_hours_accepted,
            "norm_hours_total": domain.norm_hours_total,
            "burnup": list(domain.burnup or []),
            "increments": list(domain.increments or []),
            "backlog_item_external_ids": list(
                domain.backlog_item_external_ids or []
            ),
            "forecast_acceptance_date": domain.forecast_acceptance_date,
            "forecast_generated_at": domain.forecast_generated_at,
            "plan_deviation_norm_hours": domain.plan_deviation_norm_hours,
            "plan_deviation_days": domain.plan_deviation_days,
            "coverage_applied": domain.coverage_applied,
            "section_scope": (
                None
                if domain.section_scope is None
                else list(domain.section_scope)
            ),
            "section_coverage": (
                None
                if domain.section_coverage is None
                else [dict(row) for row in domain.section_coverage]
            ),
            "uncovered_sections": list(domain.uncovered_sections or []),
            "out_of_scope_waves": domain.out_of_scope_waves,
            "data_state": domain.data_state,
            "completeness": (
                None
                if domain.completeness is None
                else dict(domain.completeness)
            ),
            "source": domain.source,
            "payload_version": domain.payload_version,
            "payload_hash": domain.payload_hash,
            "raw": dict(domain.raw or {}),
            "received_at": domain.received_at,
        }

    @staticmethod
    def _to_domain(model: StageProgressModel) -> StageProgress:
        return StageProgress(
            id=model.id,
            release_stage_id=model.release_stage_id,
            contract=model.contract,
            external_id=model.external_id,
            increment_status=model.increment_status,
            status_changed_at=model.status_changed_at,
            norm_hours_accepted=model.norm_hours_accepted,
            norm_hours_total=model.norm_hours_total,
            burnup=list(model.burnup or []),
            increments=list(model.increments or []),
            backlog_item_external_ids=list(
                model.backlog_item_external_ids or []
            ),
            forecast_acceptance_date=model.forecast_acceptance_date,
            forecast_generated_at=model.forecast_generated_at,
            plan_deviation_norm_hours=model.plan_deviation_norm_hours,
            plan_deviation_days=model.plan_deviation_days,
            coverage_applied=model.coverage_applied,
            section_scope=(
                None
                if model.section_scope is None
                else list(model.section_scope)
            ),
            section_coverage=(
                None
                if model.section_coverage is None
                else [dict(row) for row in model.section_coverage]
            ),
            uncovered_sections=list(model.uncovered_sections or []),
            out_of_scope_waves=model.out_of_scope_waves,
            data_state=model.data_state,
            completeness=(
                None
                if model.completeness is None
                else dict(model.completeness)
            ),
            source=model.source,
            payload_version=model.payload_version,
            payload_hash=model.payload_hash,
            raw=dict(model.raw or {}),
            received_at=model.received_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
