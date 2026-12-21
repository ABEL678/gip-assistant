"""GoalService — бизнес-логика целей."""

import logging
from typing import Any
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    ACTION_APPROVE_FROM_PROPOSAL,
    ENTITY_GOAL,
    ENTITY_GOAL_PROPOSAL,
    DecisionJournalEntry,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.user import User
from backend.src.domain.ports.decision_journal import DecisionJournalRepository
from backend.src.domain.ports.repositories import GoalRepository, PremiseRepository
from backend.src.domain.services.proposal_errors import ProposalConflictError

logger = logging.getLogger(__name__)


class GoalService:
    """Сервис работы с целями (Goal)."""

    def __init__(
        self,
        repo: GoalRepository,
        premise_repo: PremiseRepository,
        journal_repo: DecisionJournalRepository | None = None,
    ) -> None:
        self._repo = repo
        self._premise_repo = premise_repo
        self._journal_repo = journal_repo

    async def get(self, goal_id: UUID) -> Goal | None:
        """Найти цель по ID."""
        return await self._repo.get_by_id(goal_id)

    async def list_by_project(self, project_id: UUID) -> list[Goal]:
        """Список целей проекта."""
        return await self._repo.list_by_project(project_id)

    async def create(
        self,
        project_id: UUID,
        formulation: str,
        premise_ids: list[UUID] | None = None,
        **kwargs,
    ) -> Goal:
        """Создать цель.

        Args:
            project_id: UUID проекта.
            formulation: Формулировка цели (не пустая).
            premise_ids: Список ID вводных-источников.

        Raises:
            ValueError: если formulation пустое или premise_ids не найдены.
        """
        formulation = formulation.strip()
        if not formulation:
            raise ValueError("Формулировка цели не может быть пустой")

        premise_ids = premise_ids or []
        if premise_ids:
            for pid in premise_ids:
                premise = await self._premise_repo.get_by_id(pid)
                if premise is None:
                    raise ValueError(
                        f"Вводная {pid} не найдена для связи с целью"
                    )
                if UUID(str(premise.project_id)) != UUID(str(project_id)):
                    raise ValueError(
                        f"Вводная {pid} принадлежит другому проекту"
                    )

        goal = Goal(
            project_id=project_id,
            formulation=formulation,
            premise_ids=premise_ids,
            **kwargs,
        )
        return await self._repo.save(goal)

    async def update(
        self,
        goal_id: UUID,
        **kwargs,
    ) -> Goal:
        """Обновить цель.

        Args:
            goal_id: UUID цели.

        Raises:
            ValueError: если цель не найдена.
        """
        goal = await self._repo.get_by_id(goal_id)
        if goal is None:
            raise ValueError(f"Цель {goal_id} не найдена")

        # Проверяем premise_ids если они переданы
        if "premise_ids" in kwargs and kwargs["premise_ids"] is not None:
            for pid in kwargs["premise_ids"]:
                premise = await self._premise_repo.get_by_id(pid)
                if premise is None:
                    raise ValueError(
                        f"Вводная {pid} не найдена для связи с целью"
                    )
                if UUID(str(premise.project_id)) != UUID(str(goal.project_id)):
                    raise ValueError(
                        f"Вводная {pid} принадлежит другому проекту"
                    )

        for key, value in kwargs.items():
            if value is not None and hasattr(goal, key):
                setattr(goal, key, value)

        return await self._repo.save(goal)

    async def delete(self, goal_id: UUID) -> None:
        """Удалить цель.

        Raises:
            ValueError: если цель не найдена.
        """
        goal = await self._repo.get_by_id(goal_id)
        if goal is None:
            raise ValueError(f"Цель {goal_id} не найдена")

        await self._repo.delete(goal_id)

    # ---------- След «утверждено из предложения» (G-B06) ----------

    async def ensure_proposal_approvable(
        self, project_id: UUID, proposal_id: UUID | None
    ) -> None:
        """Отклонённое предложение утвердить нельзя (409 на границе API)."""
        if self._journal_repo is None or proposal_id is None:
            return
        entry = await self._journal_repo.latest_rejection(
            project_id=project_id, proposal_id=proposal_id
        )
        if entry is not None and entry.entity_type == ENTITY_GOAL_PROPOSAL:
            raise ProposalConflictError(
                "Предложение цели отклонено — утвердить его нельзя; "
                "обновите список предложений"
            )

    async def record_proposal_approval(
        self,
        *,
        project_id: UUID,
        goal_id: UUID,
        proposal_id: UUID | None,
        actor: User,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Записать в журнал «цель утверждена из предложения».

        Без `proposal_id` (legacy-клиент) запись не создаётся: следа
        «из предложения» нет, журнал не должен показывать несуществующее
        утверждение из предложения (MINOR-3).
        """
        if self._journal_repo is None or proposal_id is None:
            return
        await self._journal_repo.save(
            DecisionJournalEntry(
                project_id=project_id,
                action=ACTION_APPROVE_FROM_PROPOSAL,
                entity_type=ENTITY_GOAL,
                entity_id=goal_id,
                proposal_id=proposal_id,
                actor_user_id=actor.id,
                actor_role=actor.role.value,
                details=details,
            )
        )
