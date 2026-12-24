"""Доменные сущности журнала решений/предложений (G-B05/G-B06).

Единый append-only журнал человеческих решений: подтверждение/отклонение
предложений, утверждение сущностей из предложения, переходы
ManagementDecision. Домен чистый: без FastAPI / SQLAlchemy / Pydantic.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import RfiEscalationProposalStatus

# ---------- Действия журнала (строки, как AgentLog.action) ----------

ACTION_APPROVE_FROM_PROPOSAL = "approve_from_proposal"
ACTION_REJECT_PROPOSAL = "reject_proposal"
ACTION_PROPOSE_ESCALATION = "propose_escalation"
ACTION_CONFIRM_ESCALATION = "confirm_escalation"
ACTION_REJECT_ESCALATION = "reject_escalation"
ACTION_MANUAL_ESCALATION = "manual_escalation"
ACTION_STATUS_TRANSITION = "status_transition"

# ---------- Действия G-B08: черновик решения и реализационный план ----------
# Черновик ManagementDecision меняется только до утверждения; план
# реализации — только у утверждённого решения до передачи. Каждое изменение
# пишется в журнал отдельным действием (кто/когда/основание/результат).

ACTION_UPDATE_DECISION_DRAFT = "update_decision_draft"
ACTION_CREATE_PLAN = "create_plan"
ACTION_UPDATE_PLAN = "update_plan"
ACTION_MARK_PLAN_READY = "mark_plan_ready"
ACTION_ADD_PLAN_ITEM = "add_plan_item"
ACTION_UPDATE_PLAN_ITEM = "update_plan_item"
ACTION_REMOVE_PLAN_ITEM = "remove_plan_item"

# ---------- Типы сущностей журнала ----------

ENTITY_GOAL = "goal"
ENTITY_DECISION = "decision"
ENTITY_RFI = "rfi"
ENTITY_MANAGEMENT_DECISION = "management_decision"
ENTITY_GOAL_PROPOSAL = "goal_proposal"
ENTITY_DECISION_PROPOSAL = "decision_proposal"
ENTITY_RFI_PROPOSAL = "rfi_proposal"
ENTITY_RFI_ESCALATION_PROPOSAL = "rfi_escalation_proposal"
ENTITY_IMPLEMENTATION_PLAN = "implementation_plan"

#: Типы предложений, отклонение которых хранится в журнале.
PROPOSAL_ENTITY_TYPES = frozenset(
    {
        ENTITY_GOAL_PROPOSAL,
        ENTITY_DECISION_PROPOSAL,
        ENTITY_RFI_PROPOSAL,
    }
)


@dataclass
class DecisionJournalEntry:
    """Запись журнала решений/предложений (кто, что, когда, основание)."""

    project_id: UUID
    action: str
    entity_type: str
    entity_id: UUID | None = None
    proposal_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_role: str | None = None
    reason: str | None = None
    from_status: str | None = None
    to_status: str | None = None
    details: dict[str, Any] | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None


@dataclass(frozen=True)
class RfiEscalationItem:
    """Пункт предложения эскалации RFI: основание и последствие."""

    rfi_id: UUID
    title: str
    rfi_state: str | None
    rfi_due_date: str | None
    days_overdue: int
    basis: str
    consequence: str
    cause_type: str | None = None  # "decision" | "goal" | None
    cause_id: UUID | None = None

    def to_db(self) -> dict[str, Any]:
        """JSONB-представление пункта."""
        return {
            "rfi_id": str(self.rfi_id),
            "title": self.title,
            "rfi_state": self.rfi_state,
            "rfi_due_date": self.rfi_due_date,
            "days_overdue": self.days_overdue,
            "basis": self.basis,
            "consequence": self.consequence,
            "cause_type": self.cause_type,
            "cause_id": str(self.cause_id) if self.cause_id else None,
        }

    @classmethod
    def from_db(cls, data: dict[str, Any]) -> "RfiEscalationItem":
        cause_id = data.get("cause_id")
        return cls(
            rfi_id=UUID(str(data["rfi_id"])),
            title=str(data.get("title", "")),
            rfi_state=data.get("rfi_state"),
            rfi_due_date=data.get("rfi_due_date"),
            days_overdue=int(data.get("days_overdue", 0)),
            basis=str(data.get("basis", "")),
            consequence=str(data.get("consequence", "")),
            cause_type=data.get("cause_type"),
            cause_id=UUID(str(cause_id)) if cause_id else None,
        )


@dataclass
class RfiEscalationProposal:
    """Предложение эскалации просроченных RFI (G-B05).

    Создаётся детерминированным правилом агента RFI (вне ИИ). Состояние
    RFI не меняет: эскалация применяется только подтверждением ГИП/ADMIN.
    """

    project_id: UUID
    items: list[RfiEscalationItem] = field(default_factory=list)
    status: RfiEscalationProposalStatus = RfiEscalationProposalStatus.PROPOSED
    created_by: UUID | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    reason: str | None = None
    outcome: dict[str, Any] | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
