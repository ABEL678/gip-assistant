"""RfiProposalService — правила вывода RFI (spec_week_4.md §6).

Система предлагает — ГИП утверждает (DOMAIN.md §2).
3 правила: decision_без_ид, rfi_просрочен, goal_без_данных
(«когда данных нет»: вердикт валидатора `NO_DATA`, Веха 1).
Поверх правил — серверная дедупликация уже обработанных источников.
"""

import logging
from datetime import date, timedelta
from uuid import NAMESPACE_DNS, UUID, uuid5

from backend.src.application.dto.rfi import RfiProposal
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import (
    DecisionRepository,
    GoalRepository,
    RfiRepository,
)
from backend.src.domain.value_objects.enums import (
    DecisionState,
    GoalState,
    RfiState,
    VerificationStatus,
)

logger = logging.getLogger(__name__)

DECISION_AGE_DAYS = 5
RFI_DUE_DATE_DELTA_DAYS = 14

# Терминальные состояния RFI: по такой причине новый RFI не предлагается.
TERMINAL_RFI_STATES = frozenset({RfiState.CLOSED, RfiState.REGISTERED})

# Белый список состояний цели: RFI предлагается только по активной цели.
# Белый список, а не чёрный (`!= cancelled`): новая терминальная стадия
# (сегодня — `achieved`) не должна по умолчанию попадать в предложения.
ACTIVE_GOAL_STATES = frozenset({GoalState.PLAN, GoalState.IN_PROGRESS})


def goal_rfi_blocked_reason(goal: Goal) -> str | None:
    """Почему RFI по причине-цели больше не обоснован (`None` — обоснован).

    Используется на подтверждении предложения (`POST .../rfis/from-proposal`):
    между показом предложения и кликом ГИП цель могла получить новый вердикт
    валидатора или закрыться, поэтому основание перепроверяется. Второй
    валидатор не заводится — читается последний **сохранённый** вердикт
    (`Goal.verification_status`), а не текущее состояние данных.
    """
    if goal.state not in ACTIVE_GOAL_STATES:
        active = ", ".join(sorted(s.value for s in ACTIVE_GOAL_STATES))
        return (
            f"Цель «{goal.formulation}» в состоянии «{goal.state.value}»:"
            f" RFI предлагается только для активных целей ({active}),"
            " предложение устарело — обновите список предложений"
        )
    verdict = goal.verification_status
    if verdict != VerificationStatus.NO_DATA:
        verdict_label = verdict.value if verdict is not None else "нет вердикта"
        return (
            f"Последний сохранённый вердикт цели «{goal.formulation}» —"
            f" «{verdict_label}», а не «нет данных» (no_data):"
            " основание для RFI отпало — обновите список предложений"
        )
    return None


class RfiProposalService:
    """Сервис предложений RFI.

    Прогоняет решения, цели и RFI проекта через правила и агрегирует результаты.
    Не сохраняет в БД — возвращает эфемерный список предложений.
    Дедупликация: источник с открытым RFI и уже эскалированный RFI
    повторно не предлагаются (без поля processed_at).

    Правило «когда данных нет» не прогоняет валидатор повторно: оно читает
    уже сохранённый вердикт `Goal.verification_status` (DOMAIN.md §4.4.1,
    `RuleBasedGoalValidator`), поэтому второго валидатора нет. Вердикт —
    последний сохранённый, текущее состояние данных правило не проверяет.
    """

    def __init__(
        self,
        decision_repo: DecisionRepository,
        rfi_repo: RfiRepository,
        goal_repo: GoalRepository,
    ) -> None:
        self._decision_repo = decision_repo
        self._rfi_repo = rfi_repo
        self._goal_repo = goal_repo

    async def propose_rfis(self, project_id: UUID) -> list[RfiProposal]:
        """Предложить RFI для проекта.

        Правила:
        1. decision_без_ид — Decision в state plan/in_progress,
           нет связанных Premise, created_at > N дней назад.
        2. rfi_просрочен — Task is_rfi=true, rfi_due_date < today,
           rfi_state NOT IN (closed, registered).
        3. goal_без_данных — последний сохранённый вердикт
           `Goal.verification_status == no_data` (вердикт
           агента-валидатора) и цель активна (`ACTIVE_GOAL_STATES`).

        Args:
            project_id: UUID проекта.

        Returns:
            Список предложений RFI (не сохраняется в БД).
        """
        decisions = await self._decision_repo.list_by_project(project_id)
        overdue_rfis = await self._rfi_repo.list_overdue(
            date.today(), project_id
        )
        goals = await self._goal_repo.list_by_project(project_id)

        logger.info(
            "Proposing rfis for project %s: %d decisions, %d goals, %d overdue",
            project_id,
            len(decisions),
            len(goals),
            len(overdue_rfis),
        )

        proposals: list[RfiProposal] = []
        for decision in decisions:
            proposals.extend(self._rule_decision_without_ids(decision))

        for task in overdue_rfis:
            proposals.extend(self._rule_rfi_overdue(task))

        for goal in goals:
            proposals.extend(self._rule_goal_without_data(goal))

        proposals = await self._deduplicate(project_id, proposals)

        # Детерминированные id для UI-ключей
        ns = uuid5(NAMESPACE_DNS, "gip-assistant-rfi-proposals")
        for p in proposals:
            if p.id is None:
                seed = (
                    f"{p.rule}:{p.formulation}:{p.existing_rfi_id}"
                    f":{p.reason_decision_id}:{p.reason_goal_id}"
                )
                p.id = uuid5(ns, seed)

        logger.info(
            "Proposed %d rfis for project %s",
            len(proposals),
            project_id,
        )
        return proposals

    # ---------- Дедупликация ----------

    async def _deduplicate(
        self, project_id: UUID, proposals: list[RfiProposal]
    ) -> list[RfiProposal]:
        """Убрать предложения, которые уже обработаны.

        - create — если по тому же источнику (Decision или Goal) уже есть
          открытый RFI (rfi_state не в TERMINAL_RFI_STATES; None считается
          открытым);
        - escalate — если RFI уже эскалирован (предложение обработано).
        """
        project_rfis = await self._rfi_repo.list_rfis_by_project(project_id)

        open_cause_decision_ids = {
            rfi.rfi_cause_decision_id
            for rfi in project_rfis
            if rfi.rfi_cause_decision_id is not None
            and (
                rfi.rfi_state is None
                or rfi.rfi_state not in TERMINAL_RFI_STATES
            )
        }
        open_cause_goal_ids = {
            rfi.rfi_cause_goal_id
            for rfi in project_rfis
            if rfi.rfi_cause_goal_id is not None
            and (
                rfi.rfi_state is None
                or rfi.rfi_state not in TERMINAL_RFI_STATES
            )
        }
        escalated_ids = {
            rfi.id
            for rfi in project_rfis
            if rfi.rfi_state == RfiState.ESCALATED
        }

        kept: list[RfiProposal] = []
        for proposal in proposals:
            if (
                proposal.action == "create"
                and proposal.reason_decision_id in open_cause_decision_ids
            ):
                continue
            if (
                proposal.action == "create"
                and proposal.reason_goal_id in open_cause_goal_ids
            ):
                continue
            if (
                proposal.action == "escalate"
                and proposal.existing_rfi_id in escalated_ids
            ):
                continue
            kept.append(proposal)

        dropped = len(proposals) - len(kept)
        if dropped:
            logger.info(
                "Deduplicated %d rfi proposals for project %s",
                dropped,
                project_id,
            )
        return kept


    # ---------- Правила ----------

    def _rule_decision_without_ids(
        self,
        decision: Decision,
    ) -> list[RfiProposal]:
        """Правило 1 — decision_без_ид.

        Decision в state plan/in_progress, нет связанных Premise,
        created_at > DECISION_AGE_DAYS дней назад.
        """
        if decision.state not in (DecisionState.PLAN, DecisionState.IN_PROGRESS):
            return []
        if decision.premise_ids:
            return []
        if decision.created_at is None:
            return []
        age = date.today() - decision.created_at.date()
        if age.days < DECISION_AGE_DAYS:
            return []

        return [
            RfiProposal(
                id=None,
                action="create",
                rule="decision_без_ид",
                formulation=f"Запросить ИД для решения: {decision.formulation}",
                rationale=None,
                reason_decision_id=decision.id,
                existing_rfi_id=None,
                rfi_due_date=date.today() + timedelta(days=RFI_DUE_DATE_DELTA_DAYS),
            )
        ]

    def _rule_rfi_overdue(self, task: Task) -> list[RfiProposal]:
        """Правило 2 — rfi_просрочен.

        Task is_rfi=true, rfi_due_date < today,
        rfi_state NOT IN (closed, registered).
        """
        if task.rfi_state is None:
            return []
        if task.rfi_due_date is None:
            return []
        if task.rfi_state in (RfiState.CLOSED, RfiState.REGISTERED):
            return []
        if task.rfi_due_date >= date.today():
            return []

        days_overdue = (date.today() - task.rfi_due_date).days

        return [
            RfiProposal(
                id=None,
                action="escalate",
                rule="rfi_просрочен",
                formulation=f"Эскалировать RFI: {task.title}",
                rationale=f"Просрочен на {days_overdue} дней",
                reason_decision_id=None,
                existing_rfi_id=task.id,
                rfi_due_date=None,
            )
        ]

    def _rule_goal_without_data(self, goal: Goal) -> list[RfiProposal]:
        """Правило 3 — goal_без_данных («RFI-предложение, когда данных нет»).

        Признак «данных нет» не вычисляется заново: берётся **последний
        сохранённый** вердикт агента-валидатора
        `Goal.verification_status == no_data` (`RuleBasedGoalValidator`,
        DOMAIN.md §4.4.1: «нет данных — сигнал к RFI»). Свежести вердикта
        правило не гарантирует: статус обновляется прогоном валидатора и не
        отражает правки данных, сделанные в обход него. Предлагается только
        активная цель (белый список `ACTIVE_GOAL_STATES`).
        """
        if goal.state not in ACTIVE_GOAL_STATES:
            return []
        if goal.verification_status != VerificationStatus.NO_DATA:
            return []

        return [
            RfiProposal(
                id=None,
                action="create",
                rule="goal_без_данных",
                formulation=f"Запросить ИД для цели: {goal.formulation}",
                rationale=(
                    "По последнему сохранённому вердикту валидатора у цели"
                    " «нет данных» (no_data) — не хватает вводных с"
                    " владельцем. RFI запросит недостающие ИД. Вердикт"
                    " виден в проверке цели; свежесть данных он не"
                    " гарантирует — при сомнении перепроверьте цель."
                    " RFI создаётся подтверждением этого предложения"
                    " (кнопка «Создать») либо вручную на странице RFI"
                    " проекта."
                ),
                reason_decision_id=None,
                reason_goal_id=goal.id,
                existing_rfi_id=None,
                rfi_due_date=date.today()
                + timedelta(days=RFI_DUE_DATE_DELTA_DAYS),
            )
        ]
