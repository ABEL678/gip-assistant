"""SQLAlchemy-реализация PresentationOutcomeRepository (шаг 5.3).

Append-only протоколы К5: вставка идемпотентна на уровне БД
(`ON CONFLICT DO NOTHING` по `uq_presentation_outcomes_idempotency`).
Редактирования фактов нет — только чтение и материализация замечаний.
"""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.presentation_outcome import (
    PresentationOutcomeModel,
)
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.ports.repositories import PresentationOutcomeRepository
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    PresentationOutcomeStatus,
)


class SqlAlchemyPresentationOutcomeRepository(PresentationOutcomeRepository):
    """Протоколы предъявления К5 на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_if_absent(self, entry: PresentationOutcome) -> bool:
        stmt = (
            pg_insert(PresentationOutcomeModel)
            .values(**self._to_row(entry))
            .on_conflict_do_nothing(
                index_elements=["source", "external_id", "payload_version"]
            )
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return bool(result.rowcount)

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[PresentationOutcome]:
        stmt = (
            select(PresentationOutcomeModel)
            .where(
                PresentationOutcomeModel.release_stage_id
                == release_stage_id
            )
            .order_by(
                PresentationOutcomeModel.presented_at,
                PresentationOutcomeModel.received_at,
                PresentationOutcomeModel.created_at,
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def exists(
        self,
        source: ExternalIdSource,
        external_id: str,
        payload_version: str,
    ) -> bool:
        stmt = (
            select(PresentationOutcomeModel.id)
            .where(
                PresentationOutcomeModel.source == source,
                PresentationOutcomeModel.external_id == external_id,
                PresentationOutcomeModel.payload_version == payload_version,
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def get_by_id(
        self, outcome_id: UUID
    ) -> PresentationOutcome | None:
        """Протокол по внутреннему UUID (пакет 2 методик: источник дерева)."""
        model = await self._session.get(PresentationOutcomeModel, outcome_id)
        if model is None:
            return None
        return self._to_domain(model)

    async def latest_version(
        self,
        release_stage_id: UUID,
        external_id: str,
    ) -> str | None:
        stmt = (
            select(PresentationOutcomeModel.payload_version)
            .where(
                PresentationOutcomeModel.release_stage_id == release_stage_id,
                PresentationOutcomeModel.external_id == external_id,
            )
            .order_by(
                PresentationOutcomeModel.received_at.desc(),
                PresentationOutcomeModel.created_at.desc(),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def set_remark_actions(
        self,
        outcome_id: UUID,
        actions: list[dict],
    ) -> None:
        await self._session.execute(
            update(PresentationOutcomeModel)
            .where(PresentationOutcomeModel.id == outcome_id)
            .values(remark_actions=list(actions))
        )
        await self._session.flush()

    # ---------- Mapping ----------

    @staticmethod
    def _to_row(domain: PresentationOutcome) -> dict:
        return {
            "id": domain.id,
            "release_stage_id": domain.release_stage_id,
            "external_id": domain.external_id,
            "increment_external_id": domain.increment_external_id,
            "outcome": domain.outcome,
            "presented_at": domain.presented_at,
            "remarks": list(domain.remarks or []),
            "backlog_item_external_ids": list(
                domain.backlog_item_external_ids or []
            ),
            "remark_actions": list(domain.remark_actions or []),
            "source": domain.source,
            "payload_version": domain.payload_version,
            "payload_hash": domain.payload_hash,
            "raw": dict(domain.raw or {}),
            "received_at": domain.received_at,
        }

    @staticmethod
    def _to_domain(model: PresentationOutcomeModel) -> PresentationOutcome:
        return PresentationOutcome(
            id=model.id,
            release_stage_id=model.release_stage_id,
            external_id=model.external_id,
            increment_external_id=model.increment_external_id,
            outcome=PresentationOutcomeStatus(model.outcome),
            presented_at=model.presented_at,
            remarks=list(model.remarks or []),
            backlog_item_external_ids=list(
                model.backlog_item_external_ids or []
            ),
            remark_actions=list(model.remark_actions or []),
            source=model.source,
            payload_version=model.payload_version,
            payload_hash=model.payload_hash,
            raw=dict(model.raw or {}),
            received_at=model.received_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
