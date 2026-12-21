"""Порты журнала решений/предложений и предложений эскалации RFI (G-B05/G-B06)."""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    DecisionJournalEntry,
    RfiEscalationProposal,
)
from backend.src.domain.value_objects.enums import RfiEscalationProposalStatus


class DecisionJournalRepository(ABC):
    """Порт единого журнала решений/предложений (append-only)."""

    @abstractmethod
    async def save(self, entry: DecisionJournalEntry) -> DecisionJournalEntry:
        """Записать решение/предложение (merge по id)."""

    @abstractmethod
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
        """Последние записи (created_at DESC, id DESC) с фильтрами."""

    @abstractmethod
    async def latest_rejection(
        self, *, project_id: UUID, proposal_id: UUID
    ) -> DecisionJournalEntry | None:
        """Последнее отклонение предложения (любого типа) или None."""

    @abstractmethod
    async def list_rejections(
        self, *, project_id: UUID, entity_types: Iterable[str]
    ) -> list[DecisionJournalEntry]:
        """Все отклонения предложений указанных типов (created_at ASC)."""

    @abstractmethod
    async def list_transitions(
        self, *, entity_type: str, entity_id: UUID
    ) -> list[DecisionJournalEntry]:
        """История переходов сущности (created_at ASC, id ASC)."""


class RfiEscalationProposalRepository(ABC):
    """Порт предложений эскалации RFI (G-B05)."""

    @abstractmethod
    async def save(
        self, proposal: RfiEscalationProposal
    ) -> RfiEscalationProposal:
        """Сохранить предложение (merge по id)."""

    @abstractmethod
    async def get(self, proposal_id: UUID) -> RfiEscalationProposal | None:
        """Найти предложение по ID."""

    @abstractmethod
    async def get_for_update(
        self, proposal_id: UUID
    ) -> RfiEscalationProposal | None:
        """Найти предложение по ID с блокировкой строки (SELECT FOR UPDATE)."""

    @abstractmethod
    async def list_by_project(
        self,
        project_id: UUID,
        *,
        status: RfiEscalationProposalStatus | None = None,
        limit: int = 50,
    ) -> list[RfiEscalationProposal]:
        """Предложения проекта (created_at DESC), фильтр по статусу."""
