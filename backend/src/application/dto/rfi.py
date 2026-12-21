"""DTO для RFI (spec_week_4.md §4)."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.src.domain.value_objects.enums import RfiState, TaskStatus


class RfiBase(BaseModel):
    rfi_cause_decision_id: UUID | None = None
    rfi_cause_goal_id: UUID | None = None
    rfi_due_date: date | None = None
    rfi_state: RfiState | None = RfiState.OPEN
    title: str = Field(
        ..., min_length=1, max_length=1000
    )  # в домене Task поле называется title; formulation — только у эфемерной RfiProposal (6.12b)
    deadline: date | None = None
    assignee_id: UUID | None = None
    is_complex: bool = False


class RfiCreate(RfiBase):
    # project_id передаётся в path-параметре (spec_week_4 §4), не из DTO
    pass


class RfiUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=1000)
    deadline: date | None = None
    assignee_id: UUID | None = None
    is_complex: bool | None = None
    rfi_cause_decision_id: UUID | None = None
    rfi_cause_goal_id: UUID | None = None
    rfi_due_date: date | None = None
    rfi_state: RfiState | None = None


class RfiEscalateIn(BaseModel):
    """Необязательное тело ручной эскалации RFI: основание/причина.

    Старые клиенты шлют POST без тела — тогда основание в журнале «manual».
    """

    reason: str | None = Field(default=None, max_length=2000)


class RfiRead(RfiBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    description: str | None = None  # обоснование RFI (rationale предложения); у старых RFI — null
    #: терпимое чтение M-3: None + status_raw; без умолчания (N-6): поле
    #: обязано присутствовать, значение может быть `null`.
    status: TaskStatus | None
    #: Фактический код нераспознанного статуса (`null` у здоровой строки).
    status_raw: str | None
    sort_order: int
    source: str
    is_complex: bool
    created_at: datetime
    updated_at: datetime
    premise_ids: list[UUID] = Field(default_factory=list)
    #: След «утверждено из предложения» (G-B06); null у обычных RFI.
    source_proposal_id: UUID | None = None
    proposal_approved_by: UUID | None = None
    proposal_approved_at: datetime | None = None


class RfiProposal(BaseModel):
    """Эфемерное предложение RFI (не сохраняется в БД)."""

    id: UUID | None = None  # uuid5 для UI-ключей (устанавливается в сервисе)
    action: Literal["create", "escalate"]
    #: "decision_без_ид" | "rfi_просрочен" | "goal_без_данных"
    rule: str
    formulation: str
    rationale: str | None = None
    reason_decision_id: UUID | None = None
    #: Причина-цель («данных нет»: `Goal.verification_status == no_data`).
    reason_goal_id: UUID | None = None
    existing_rfi_id: UUID | None = None
    rfi_due_date: date | None = None
    #: Ревью предложения (G-B06): active | rejected + след отклонения.
    status: str = "active"
    rejected_by: UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None

    @model_validator(mode="after")
    def _check_action_fields(self):
        if self.action == "create" and self.existing_rfi_id is not None:
            raise ValueError("existing_rfi_id only for escalate")
        if self.action == "escalate" and self.existing_rfi_id is None:
            raise ValueError("existing_rfi_id required for escalate")
        if (
            self.reason_decision_id is not None
            and self.reason_goal_id is not None
        ):
            raise ValueError(
                "ровно одна причина: reason_decision_id XOR reason_goal_id"
            )
        return self


class RfiProposalApprove(BaseModel):
    """Утверждение предложения RFI (action=create).

    Причина ровно одна: `rfi_cause_decision_id` XOR `rfi_cause_goal_id`
    (как в `RfiService.create`). Поле решения перестало быть обязательным
    аддитивно: старые запросы (только решение) валидны по-прежнему.
    """

    formulation: str
    rationale: str | None = None
    rfi_cause_decision_id: UUID | None = None
    rfi_cause_goal_id: UUID | None = None
    rfi_due_date: date
    rfi_state: RfiState = RfiState.OPEN
    #: Идентификатор предложения для следа «утверждено из предложения».
    proposal_id: UUID | None = None

    @model_validator(mode="after")
    def _check_single_cause(self):
        if (self.rfi_cause_decision_id is None) == (
            self.rfi_cause_goal_id is None
        ):
            raise ValueError(
                "ровно одна причина обязательна: "
                "rfi_cause_decision_id XOR rfi_cause_goal_id"
            )
        return self
