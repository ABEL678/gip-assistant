"""RfiAgentService — агент RFI (G-B05: предложение, а не мутация).

Периметр агента (DOMAIN.md §9.2.1, RULES.md §12.5):
- читает только проекцию существующих сервисов (`RfiService.list_by_project`);
- прямого доступа к БД/SQL не имеет;
- детерминированное правило вне ИИ: просрочка → предложение эскалации;
- `run` НЕ меняет `rfi_state`: он формирует предложение с основанием
  (просрочка/статус/причина) и последствием и пишет попытку в `AgentLog` и
  единый журнал решений (`decision_journal`);
- эскалацию применяет только подтверждение уполномоченной роли (ГИП/ADMIN)
  через `confirm`; `reject` состояние RFI не меняет.

До шага 4.3 (`gip-mcp-gateway`) агент работает внутри backend, без сетевых
вызовов и сторонних MCP. Планировщика нет — только ручной запуск.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.decision_journal import (
    ACTION_CONFIRM_ESCALATION,
    ACTION_PROPOSE_ESCALATION,
    ACTION_REJECT_ESCALATION,
    ENTITY_RFI_ESCALATION_PROPOSAL,
    DecisionJournalEntry,
    RfiEscalationItem,
    RfiEscalationProposal,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.ports.decision_journal import (
    DecisionJournalRepository,
    RfiEscalationProposalRepository,
)
from backend.src.domain.ports.repositories import AgentLogRepository
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.proposal_review import normalize_reason
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.value_objects.enums import (
    RfiEscalationProposalStatus,
    RfiState,
    UserRole,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RfiAgentRunResult:
    """Итог ручного запуска агента RFI: предложение (без мутаций RFI)."""

    project_id: UUID
    checked: int
    proposal_id: UUID | None
    items: tuple[RfiEscalationItem, ...]
    status: str  # "proposed" | "empty"
    log_id: UUID | None


class RfiAgentService:
    """Агент RFI: просрочка → предложение эскалации → журнал."""

    AGENT_NAME = "rfi_agent"

    # Действия агента (границы автономии: только чтение и предложение)
    ACTION_RUN = "run"
    ACTION_LIST_OVERDUE = "list_overdue"
    ACTION_PROPOSE = "propose_escalation"

    # Расширяется только решением владельца (план шага 4.2, §1.2).
    ALLOWED_ACTIONS: frozenset[str] = frozenset(
        {ACTION_LIST_OVERDUE, ACTION_PROPOSE}
    )

    # RFI в этих состояниях агент не трогает (closed/answered/registered —
    # ответ получен или вопрос снят; escalated — уже эскалирован).
    TERMINAL_STATES: frozenset[RfiState] = frozenset(
        {
            RfiState.CLOSED,
            RfiState.ANSWERED,
            RfiState.REGISTERED,
            RfiState.ESCALATED,
        }
    )

    #: Последствие подтверждения — единый текст для пункта предложения.
    CONSEQUENCE = (
        "После подтверждения RFI переводится в состояние «escalated». "
        "Без подтверждения состояние RFI не меняется."
    )

    def __init__(
        self,
        rfi_service: RfiService,
        log_repo: AgentLogRepository,
        proposal_repo: RfiEscalationProposalRepository,
        journal_repo: DecisionJournalRepository,
    ) -> None:
        self._rfi_service = rfi_service
        self._log_repo = log_repo
        self._proposal_repo = proposal_repo
        self._journal_repo = journal_repo

    # ---------- Границы автономии ----------

    def ensure_action_allowed(self, action: str) -> None:
        """Проверить, что действие входит в границы автономии агента.

        Raises:
            ValueError: действие не разрешено агенту.
        """
        if action not in self.ALLOWED_ACTIONS:
            raise ValueError(
                f"Действие {action!r} вне границ автономии агента "
                f"{self.AGENT_NAME}: разрешены {sorted(self.ALLOWED_ACTIONS)}"
            )

    # ---------- Чтение (проекция) ----------

    @classmethod
    def is_overdue(cls, rfi: Task, today: date) -> bool:
        """Просрочен ли RFI на дату `today` (без учёта терминальных состояний)."""
        if rfi.rfi_due_date is None:
            return False
        if rfi.rfi_state in cls.TERMINAL_STATES:
            return False
        return rfi.rfi_due_date < today

    async def list_overdue(
        self,
        project_id: UUID,
        *,
        today: date | None = None,
    ) -> list[Task]:
        """Просроченные RFI проекта: `rfi_due_date < today` и состояние не терминальное.

        Данные — проекция `RfiService.list_by_project` (без прямых SQL-запросов).
        """
        self.ensure_action_allowed(self.ACTION_LIST_OVERDUE)
        reference_date = today or date.today()
        rfis = await self._rfi_service.list_by_project(project_id)
        return [
            rfi for rfi in rfis if self.is_overdue(rfi, reference_date)
        ]

    # ---------- Предложение: без мутации RFI ----------

    async def run(
        self,
        project_id: UUID,
        *,
        actor_user_id: UUID | None = None,
        today: date | None = None,
    ) -> RfiAgentRunResult:
        """Найти просроченные RFI и сформировать предложение эскалации.

        `rfi_state` не меняется. При непустом списке просроченных создаётся
        `RfiEscalationProposal` (статус `proposed`), пишутся записи `AgentLog`
        (запуск + пункт на каждый RFI) и запись единого журнала решений.
        """
        reference_date = today or date.today()
        overdue = await self.list_overdue(project_id, today=reference_date)
        items = [self._build_item(rfi, reference_date) for rfi in overdue]

        proposal: RfiEscalationProposal | None = None
        reused = False
        if items:
            self.ensure_action_allowed(self.ACTION_PROPOSE)
            wanted = {item.rfi_id for item in items}
            # Повторный запуск по тому же набору просрочки переиспользует
            # открытое предложение (без дублей в списке и журнале).
            for candidate in await self._proposal_repo.list_by_project(
                project_id,
                status=RfiEscalationProposalStatus.PROPOSED,
                limit=50,
            ):
                if {i.rfi_id for i in candidate.items} == wanted:
                    proposal = candidate
                    reused = True
                    break
            if proposal is None:
                proposal = await self._proposal_repo.save(
                    RfiEscalationProposal(
                        project_id=project_id,
                        items=items,
                        created_by=actor_user_id,
                    )
                )
                for item in items:
                    await self._write_log(
                        action=self.ACTION_PROPOSE,
                        project_id=project_id,
                        actor_user_id=actor_user_id,
                        entity_type="rfi",
                        entity_id=item.rfi_id,
                        result="proposed",
                        evidence={
                            "proposal_id": str(proposal.id),
                            "rfi_due_date": item.rfi_due_date,
                            "rfi_state": item.rfi_state,
                            "days_overdue": item.days_overdue,
                            "basis": item.basis,
                        },
                    )
                await self._journal_repo.save(
                    DecisionJournalEntry(
                        project_id=project_id,
                        action=ACTION_PROPOSE_ESCALATION,
                        entity_type=ENTITY_RFI_ESCALATION_PROPOSAL,
                        entity_id=proposal.id,
                        proposal_id=proposal.id,
                        actor_user_id=actor_user_id,
                        to_status=RfiEscalationProposalStatus.PROPOSED.value,
                        details={
                            "checked": len(overdue),
                            "items": [item.to_db() for item in items],
                        },
                    )
                )

        run_log = await self._write_log(
            action=self.ACTION_RUN,
            project_id=project_id,
            actor_user_id=actor_user_id,
            entity_type="project",
            entity_id=project_id,
            result="success" if proposal is not None else "skipped",
            evidence={
                "checked": len(overdue),
                "proposed": len(items),
                "proposal_id": str(proposal.id) if proposal else None,
                "reused": reused,
                "mutated": False,
            },
        )
        return RfiAgentRunResult(
            project_id=project_id,
            checked=len(overdue),
            proposal_id=proposal.id if proposal else None,
            items=tuple(items),
            status="proposed" if proposal is not None else "empty",
            log_id=run_log.id,
        )

    @classmethod
    def _build_item(
        cls, rfi: Task, reference_date: date
    ) -> RfiEscalationItem:
        """Основание и последствие для одного просроченного RFI."""
        due = rfi.rfi_due_date
        days_overdue = (reference_date - due).days if due is not None else 0
        state_value = _state_value(rfi.rfi_state) or "не задано"
        cause_type = None
        cause_id = None
        if rfi.rfi_cause_decision_id is not None:
            cause_type = "decision"
            cause_id = rfi.rfi_cause_decision_id
            cause_text = f"решение {cause_id}"
        elif rfi.rfi_cause_goal_id is not None:
            cause_type = "goal"
            cause_id = rfi.rfi_cause_goal_id
            cause_text = f"цель {cause_id}"
        else:
            cause_text = "не указана"
        basis = (
            f"Просрочка: срок ответа {_iso(due)}, просрочено на {days_overdue}"
            f" дн.; статус RFI «{state_value}»; причина: {cause_text}"
        )
        return RfiEscalationItem(
            rfi_id=rfi.id,
            title=rfi.title,
            rfi_state=state_value if rfi.rfi_state is not None else None,
            rfi_due_date=_iso(due),
            days_overdue=days_overdue,
            basis=basis,
            consequence=cls.CONSEQUENCE,
            cause_type=cause_type,
            cause_id=cause_id,
        )

    # ---------- Предложения: чтение, подтверждение, отклонение ----------

    async def list_proposals(
        self,
        project_id: UUID,
        *,
        status: RfiEscalationProposalStatus | None = None,
        limit: int = 50,
    ) -> list[RfiEscalationProposal]:
        """Предложения эскалации проекта (новые первыми)."""
        return await self._proposal_repo.list_by_project(
            project_id, status=status, limit=limit
        )

    async def confirm(
        self,
        project_id: UUID,
        proposal_id: UUID,
        *,
        user: User,
        reason: str | None = None,
        today: date | None = None,
    ) -> RfiEscalationProposal:
        """Подтвердить предложение: применить эскалацию к перечисленным RFI.

        Права: только ГИП или ADMIN (`PermissionError` иначе). Проект —
        `proposal.project_id == project_id` (чужое → `ProposalNotFoundError`).

        Идемпотентность: повторное подтверждение подтверждённого предложения
        возвращает его без новых мутаций. Отклонённое подтвердить нельзя
        (`ProposalConflictError`). Перед мутацией все RFI перепроверяются:
        если хотя бы один уже не требует эскалации (не просрочен/терминален/
        исчез) — `ProposalConflictError`, ни одна эскалация не применяется.
        """
        self._require_decider(user)
        proposal = await self._proposal_repo.get_for_update(proposal_id)
        if proposal is None or proposal.project_id != project_id:
            raise ProposalNotFoundError(
                f"Предложение эскалации {proposal_id} не найдено в проекте"
            )
        if proposal.status == RfiEscalationProposalStatus.CONFIRMED:
            return proposal
        if proposal.status == RfiEscalationProposalStatus.REJECTED:
            raise ProposalConflictError(
                "Предложение отклонено — подтвердить его нельзя; "
                "запустите анализ заново"
            )

        reference_date = today or date.today()
        eligible = {
            rfi.id: rfi
            for rfi in await self.list_overdue(
                project_id, today=reference_date
            )
        }
        stale = [
            str(item.rfi_id)
            for item in proposal.items
            if item.rfi_id not in eligible
        ]
        if stale:
            raise ProposalConflictError(
                "Предложение устарело: RFI уже не требуют эскалации ("
                + ", ".join(stale)
                + ") — запустите анализ заново"
            )

        now = datetime.now(UTC)
        escalated_outcome: list[dict[str, str | None]] = []
        for item in proposal.items:
            current = eligible[item.rfi_id]
            previous_state = _state_value(current.rfi_state)
            escalated_rfi = await self._rfi_service.escalate(item.rfi_id)
            new_state = _state_value(escalated_rfi.rfi_state)
            escalated_outcome.append(
                {
                    "rfi_id": str(item.rfi_id),
                    "previous_state": previous_state,
                    "new_state": new_state,
                    "result": "success",
                }
            )
            await self._write_log(
                action=ACTION_CONFIRM_ESCALATION,
                project_id=project_id,
                actor_user_id=user.id,
                entity_type="rfi",
                entity_id=item.rfi_id,
                result="success",
                evidence={
                    "proposal_id": str(proposal.id),
                    "basis": item.basis,
                    "previous_state": previous_state,
                    "new_state": new_state,
                },
            )

        proposal.status = RfiEscalationProposalStatus.CONFIRMED
        proposal.decided_by = user.id
        proposal.decided_at = now
        proposal.reason = normalize_reason(reason)
        proposal.outcome = {
            "escalated": escalated_outcome,
            "escalated_count": len(escalated_outcome),
        }
        saved = await self._proposal_repo.save(proposal)
        await self._journal_repo.save(
            DecisionJournalEntry(
                project_id=project_id,
                action=ACTION_CONFIRM_ESCALATION,
                entity_type=ENTITY_RFI_ESCALATION_PROPOSAL,
                entity_id=saved.id,
                proposal_id=saved.id,
                actor_user_id=user.id,
                actor_role=user.role.value,
                reason=normalize_reason(reason),
                from_status=RfiEscalationProposalStatus.PROPOSED.value,
                to_status=RfiEscalationProposalStatus.CONFIRMED.value,
                details={
                    "basis": {
                        str(item.rfi_id): item.basis
                        for item in proposal.items
                    },
                    "outcome": proposal.outcome,
                },
            )
        )
        return saved

    async def reject(
        self,
        project_id: UUID,
        proposal_id: UUID,
        *,
        user: User,
        reason: str | None = None,
    ) -> RfiEscalationProposal:
        """Отклонить предложение: состояние RFI не меняется, отказ в журнале.

        Права: только ГИП или ADMIN. Повторное отклонение идемпотентно.
        Отклонённое подтвердить нельзя; подтверждённое отклонить нельзя.
        """
        self._require_decider(user)
        proposal = await self._proposal_repo.get_for_update(proposal_id)
        if proposal is None or proposal.project_id != project_id:
            raise ProposalNotFoundError(
                f"Предложение эскалации {proposal_id} не найдено в проекте"
            )
        if proposal.status == RfiEscalationProposalStatus.REJECTED:
            return proposal
        if proposal.status == RfiEscalationProposalStatus.CONFIRMED:
            raise ProposalConflictError(
                "Предложение уже подтверждено — отклонить его нельзя"
            )

        proposal.status = RfiEscalationProposalStatus.REJECTED
        proposal.decided_by = user.id
        proposal.decided_at = datetime.now(UTC)
        proposal.reason = normalize_reason(reason)
        saved = await self._proposal_repo.save(proposal)
        await self._journal_repo.save(
            DecisionJournalEntry(
                project_id=project_id,
                action=ACTION_REJECT_ESCALATION,
                entity_type=ENTITY_RFI_ESCALATION_PROPOSAL,
                entity_id=saved.id,
                proposal_id=saved.id,
                actor_user_id=user.id,
                actor_role=user.role.value,
                reason=normalize_reason(reason),
                from_status=RfiEscalationProposalStatus.PROPOSED.value,
                to_status=RfiEscalationProposalStatus.REJECTED.value,
                details={
                    "items": [item.to_db() for item in proposal.items],
                    "mutated": False,
                },
            )
        )
        return saved

    @staticmethod
    def _require_decider(user: User) -> None:
        """Подтверждение/отклонение эскалации — только ГИП или ADMIN."""
        if not (user.is_administrator() or user.role == UserRole.GIP):
            raise PermissionError(
                "подтверждение и отклонение эскалации RFI доступно "
                "только ГИПу или администратору"
            )

    # ---------- Журнал ----------

    async def list_log(
        self,
        *,
        project_id: UUID | None = None,
        organization_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        """Последние записи журнала агента.

        G-B07: для «глобального» журнала (без `project_id`) не-администратор
        передаёт `organization_id` — выборка сужается до проектов его
        организации. Ключ передаётся только когда задан: существующие
        in-memory фейки репозитория без этого параметра не ломаются.
        """
        kwargs: dict = {"project_id": project_id, "limit": limit}
        if organization_id is not None:
            kwargs["organization_id"] = organization_id
        return await self._log_repo.list_recent(**kwargs)

    async def _write_log(
        self,
        *,
        action: str,
        project_id: UUID | None,
        actor_user_id: UUID | None,
        entity_type: str | None,
        entity_id: UUID | None,
        result: str,
        error: str | None = None,
        evidence: dict | None = None,
    ) -> AgentLogEntry:
        entry = AgentLogEntry(
            action=action,
            agent_name=self.AGENT_NAME,
            actor_user_id=actor_user_id,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            result=result,
            error=error,
            evidence=evidence,
        )
        return await self._log_repo.save(entry)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _state_value(state: RfiState | str | None) -> str | None:
    if state is None:
        return None
    return state.value if isinstance(state, RfiState) else str(state)
