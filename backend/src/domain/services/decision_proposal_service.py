"""DecisionProposalService — правила вывода решений из целей (spec_week_3 §6).

Система предлагает — ГИП утверждает (DOMAIN.md §2).
Правила (вехи 1–5): только явное, выводимое из вводных.
"""

import logging
from uuid import NAMESPACE_DNS, UUID, uuid5

from backend.src.domain.entities.decision_journal import (
    ENTITY_DECISION_PROPOSAL,
    DecisionJournalEntry,
)
from backend.src.domain.entities.decision_proposal import DecisionProposal
from backend.src.domain.entities.goal import Goal
from backend.src.domain.ports.decision_journal import DecisionJournalRepository
from backend.src.domain.ports.repositories import (
    DecisionRepository,
    GoalRepository,
)
from backend.src.domain.services.proposal_errors import ProposalNotFoundError
from backend.src.domain.services.proposal_review import (
    annotate_rejections,
    build_rejection_entry,
    latest_rejections_by_proposal,
    normalize_reason,
)
from backend.src.domain.value_objects.enums import DecisionState

logger = logging.getLogger(__name__)


class DecisionProposalService:
    """Сервис предложений решений на основе целей.

    Прогоняет Goal проекта через правила и агрегирует результаты.
    Не сохраняет в БД — возвращает эфемерный список предложений.
    Без дедупликации: один Goal может дать два предложения
    (по одному от каждого правила).
    """

    def __init__(
        self,
        goal_repo: GoalRepository,
        decision_repo: DecisionRepository,
        journal_repo: DecisionJournalRepository | None = None,
    ) -> None:
        self._goal_repo = goal_repo
        self._decision_repo = decision_repo
        self._journal_repo = journal_repo

    async def propose_decisions(
        self, project_id: UUID,
    ) -> list[DecisionProposal]:
        """Предложить решения для проекта.

        Правила:
        1. goal_без_решения — у Goal нет связанных Decision.
        2. срок_из_вводных — у Goal есть deadline и premise_ids.

        Args:
            project_id: UUID проекта.

        Returns:
            Список предложений решений (не сохраняется в БД).
        """
        goals = await self._goal_repo.list_by_project(project_id)
        decisions = await self._decision_repo.list_by_project(project_id)
        logger.info(
            "Proposing decisions for project %s: %d goals, %d decisions",
            project_id,
            len(goals),
            len(decisions),
        )

        # Цели, у которых уже есть решения (по decision_goals)
        covered_goal_ids = {
            gid for decision in decisions for gid in decision.goal_ids
        }

        proposals: list[DecisionProposal] = []
        for goal in goals:
            proposals.extend(self._rule_goal_without_decision(goal, covered_goal_ids))
            proposals.extend(self._rule_deadline_from_premises(goal))

        # Детерминированные id для UI-ключей (паттерн GoalProposalService)
        ns = uuid5(NAMESPACE_DNS, "gip-assistant-proposals")
        for p in proposals:
            if p.id is None:
                seed = f"{p.rule}:{p.formulation}:{p.goal_ids}"
                p.id = uuid5(ns, seed)

        if self._journal_repo is not None:
            rejections = await self._journal_repo.list_rejections(
                project_id=project_id,
                entity_types=(ENTITY_DECISION_PROPOSAL,),
            )
            annotate_rejections(
                proposals, latest_rejections_by_proposal(rejections)
            )

        logger.info("Proposed %d decisions for project %s", len(proposals), project_id)
        return proposals

    async def reject_proposal(
        self,
        project_id: UUID,
        proposal_id: UUID,
        *,
        actor_user_id: UUID | None,
        actor_role: str | None,
        reason: str | None = None,
    ) -> DecisionJournalEntry:
        """Отклонить предложение решения (G-B06); повтор идемпотентен."""
        if self._journal_repo is None:
            raise RuntimeError("журнал решений не подключён")
        existing = await self._journal_repo.latest_rejection(
            project_id=project_id, proposal_id=proposal_id
        )
        if (
            existing is not None
            and existing.entity_type == ENTITY_DECISION_PROPOSAL
        ):
            return existing

        proposals = await self.propose_decisions(project_id)
        target = next((p for p in proposals if p.id == proposal_id), None)
        if target is None:
            raise ProposalNotFoundError(
                f"Предложение решения {proposal_id} не найдено в проекте"
            )
        entry = build_rejection_entry(
            project_id=project_id,
            entity_type=ENTITY_DECISION_PROPOSAL,
            proposal_id=proposal_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            reason=normalize_reason(reason),
            details={"rule": target.rule, "formulation": target.formulation},
        )
        return await self._journal_repo.save(entry)

    # ---------- Правила ----------

    def _rule_goal_without_decision(
        self, goal: Goal, covered_goal_ids: set[UUID],
    ) -> list[DecisionProposal]:
        """Правило 1 — Goal без Decision → «Определить способ реализации»."""
        if goal.id in covered_goal_ids:
            return []
        return [DecisionProposal(
            formulation=f"Определить способ реализации цели: {goal.formulation}",
            rule="goal_без_решения",
            state=DecisionState.PLAN,
            goal_ids=[goal.id],
        )]

    def _rule_deadline_from_premises(self, goal: Goal) -> list[DecisionProposal]:
        """Правило 2 — Goal с deadline и premise_ids → «Обосновать срок»."""
        if goal.deadline is None or not goal.premise_ids:
            return []
        return [DecisionProposal(
            formulation=f"Обосновать срок: {goal.formulation}",
            rule="срок_из_вводных",
            rationale=f"Срок {goal.deadline} из вводных",
            state=DecisionState.PLAN,
            premise_ids=list(goal.premise_ids),
            goal_ids=[goal.id],
        )]
