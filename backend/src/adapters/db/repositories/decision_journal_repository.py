"""SQLAlchemy-реализации журнала решений и предложений эскалации RFI."""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.decision_journal import (
    DecisionJournalModel,
    RfiEscalationProposalModel,
)
from backend.src.domain.entities.decision_journal import (
    ACTION_REJECT_PROPOSAL,
    ACTION_STATUS_TRANSITION,
    DecisionJournalEntry,
    RfiEscalationItem,
    RfiEscalationProposal,
)
from backend.src.domain.ports.decision_journal import (
    DecisionJournalRepository,
    RfiEscalationProposalRepository,
)
from backend.src.domain.value_objects.enums import RfiEscalationProposalStatus


class SqlAlchemyDecisionJournalRepository(DecisionJournalRepository):
    """Единый журнал решений/предложений на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entry: DecisionJournalEntry) -> DecisionJournalEntry:
        # Клиентская метка времени (микросекунды): в PostgreSQL now() — время
        # начала транзакции, и записи одной транзакции получили бы одинаковый
        # created_at, а история переходов потеряла бы порядок.
        if entry.created_at is None:
            entry.created_at = datetime.now(UTC)
        merged = await self._session.merge(self._to_model(entry))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def list_recent(
        self,
        *,
        project_id: UUID | None = None,
        entity_type: str | None = None,
        entity_id: UUID | None = None,
        action: str | None = None,
        proposal_id: UUID | None = None,
        limit: int = 100,
    ) -> list[DecisionJournalEntry]:
        stmt = select(DecisionJournalModel)
        if project_id is not None:
            stmt = stmt.where(DecisionJournalModel.project_id == project_id)
        if entity_type is not None:
            stmt = stmt.where(DecisionJournalModel.entity_type == entity_type)
        if entity_id is not None:
            stmt = stmt.where(DecisionJournalModel.entity_id == entity_id)
        if action is not None:
            stmt = stmt.where(DecisionJournalModel.action == action)
        if proposal_id is not None:
            stmt = stmt.where(DecisionJournalModel.proposal_id == proposal_id)
        stmt = stmt.order_by(
            DecisionJournalModel.created_at.desc(),
            DecisionJournalModel.id.desc(),
        ).limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def latest_rejection(
        self, *, project_id: UUID, proposal_id: UUID
    ) -> DecisionJournalEntry | None:
        stmt = (
            select(DecisionJournalModel)
            .where(
                DecisionJournalModel.project_id == project_id,
                DecisionJournalModel.proposal_id == proposal_id,
                DecisionJournalModel.action == ACTION_REJECT_PROPOSAL,
            )
            .order_by(
                DecisionJournalModel.created_at.desc(),
                DecisionJournalModel.id.desc(),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalars().first()
        return self._to_domain(model) if model is not None else None

    async def list_rejections(
        self, *, project_id: UUID, entity_types: Iterable[str]
    ) -> list[DecisionJournalEntry]:
        types = list(entity_types)
        if not types:
            return []
        stmt = (
            select(DecisionJournalModel)
            .where(
                DecisionJournalModel.project_id == project_id,
                DecisionJournalModel.action == ACTION_REJECT_PROPOSAL,
                DecisionJournalModel.entity_type.in_(types),
            )
            .order_by(
                DecisionJournalModel.created_at.asc(),
                DecisionJournalModel.id.asc(),
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def list_transitions(
        self, *, entity_type: str, entity_id: UUID
    ) -> list[DecisionJournalEntry]:
        stmt = (
            select(DecisionJournalModel)
            .where(
                DecisionJournalModel.entity_type == entity_type,
                DecisionJournalModel.entity_id == entity_id,
                DecisionJournalModel.action == ACTION_STATUS_TRANSITION,
            )
            .order_by(
                DecisionJournalModel.created_at.asc(),
                DecisionJournalModel.id.asc(),
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: DecisionJournalModel) -> DecisionJournalEntry:
        return DecisionJournalEntry(
            id=model.id,
            project_id=model.project_id,
            action=model.action,
            entity_type=model.entity_type,
            entity_id=model.entity_id,
            proposal_id=model.proposal_id,
            actor_user_id=model.actor_user_id,
            actor_role=model.actor_role,
            reason=model.reason,
            from_status=model.from_status,
            to_status=model.to_status,
            details=model.details,
            created_at=model.created_at,
        )

    @staticmethod
    def _to_model(entry: DecisionJournalEntry) -> DecisionJournalModel:
        return DecisionJournalModel(
            id=entry.id,
            project_id=entry.project_id,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            proposal_id=entry.proposal_id,
            actor_user_id=entry.actor_user_id,
            actor_role=entry.actor_role,
            reason=entry.reason,
            from_status=entry.from_status,
            to_status=entry.to_status,
            details=entry.details,
            created_at=entry.created_at,
        )


class SqlAlchemyRfiEscalationProposalRepository(
    RfiEscalationProposalRepository
):
    """Предложения эскалации RFI на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(
        self, proposal: RfiEscalationProposal
    ) -> RfiEscalationProposal:
        merged = await self._session.merge(self._to_model(proposal))
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def get(
        self, proposal_id: UUID
    ) -> RfiEscalationProposal | None:
        model = await self._session.get(
            RfiEscalationProposalModel, proposal_id
        )
        return self._to_domain(model) if model is not None else None

    async def get_for_update(
        self, proposal_id: UUID
    ) -> RfiEscalationProposal | None:
        stmt = (
            select(RfiEscalationProposalModel)
            .where(RfiEscalationProposalModel.id == proposal_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        model = result.scalars().first()
        return self._to_domain(model) if model is not None else None

    async def list_by_project(
        self,
        project_id: UUID,
        *,
        status: RfiEscalationProposalStatus | None = None,
        limit: int = 50,
    ) -> list[RfiEscalationProposal]:
        stmt = select(RfiEscalationProposalModel).where(
            RfiEscalationProposalModel.project_id == project_id
        )
        if status is not None:
            stmt = stmt.where(RfiEscalationProposalModel.status == status)
        stmt = stmt.order_by(
            RfiEscalationProposalModel.created_at.desc(),
            RfiEscalationProposalModel.id.desc(),
        ).limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(
        model: RfiEscalationProposalModel,
    ) -> RfiEscalationProposal:
        items = [
            RfiEscalationItem.from_db(item)
            for item in (model.items or [])
        ]
        return RfiEscalationProposal(
            id=model.id,
            project_id=model.project_id,
            items=items,
            status=RfiEscalationProposalStatus(model.status),
            created_by=model.created_by,
            decided_by=model.decided_by,
            decided_at=model.decided_at,
            reason=model.reason,
            outcome=model.outcome,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(
        proposal: RfiEscalationProposal,
    ) -> RfiEscalationProposalModel:
        items: list[dict[str, Any]] = [
            item.to_db() for item in proposal.items
        ]
        return RfiEscalationProposalModel(
            id=proposal.id,
            project_id=proposal.project_id,
            status=proposal.status,
            items=items,
            created_by=proposal.created_by,
            decided_by=proposal.decided_by,
            decided_at=proposal.decided_at,
            reason=proposal.reason,
            outcome=proposal.outcome,
        )
