"""DTO для целей (Goal)."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import GoalState, VerificationStatus


class GoalSchema(BaseModel):
    """Базовые поля для целей."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    formulation: str = Field(..., min_length=1, max_length=1000)
    deadline: date | None = None
    responsible_id: uuid.UUID | None = None
    priority: int | None = None
    state: GoalState = GoalState.PLAN
    verification_status: VerificationStatus = VerificationStatus.REQUIRES_CHECK
    created_by: uuid.UUID | None = None
    premise_ids: list[uuid.UUID] = Field(default_factory=list)


class GoalCreate(GoalSchema):
    """DTO для создания цели.

    project_id берётся из URL пути.
    """

    pass


class GoalUpdate(BaseModel):
    """DTO для обновления цели (все поля опциональны)."""

    model_config = ConfigDict(populate_by_name=True)

    formulation: str | None = Field(None, min_length=1, max_length=1000)
    deadline: date | None = None
    responsible_id: uuid.UUID | None = None
    priority: int | None = None
    state: GoalState | None = None
    created_by: uuid.UUID | None = None
    premise_ids: list[uuid.UUID] | None = None


class GoalRead(GoalSchema):
    """DTO для чтения цели."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    project_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    #: След «утверждено из предложения» (G-B06); null у обычных целей.
    source_proposal_id: uuid.UUID | None = None
    proposal_approved_by: uuid.UUID | None = None
    proposal_approved_at: datetime | None = None


class GoalProposal(BaseModel):
    """Эфемерная схема для предложения цели системой.

    Используется в GoalProposalService для возврата предложенных целей.
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    formulation: str
    deadline: date | None = None
    priority: int | None = None
    premise_ids: list[uuid.UUID] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.REQUIRES_CHECK
    rule: str  # название правила: "договор_срок", "тз_требование", ...
    confidence: float = 1.0  # 1.0 = явное правило, < 1.0 = нужен LLM
    #: Ревью предложения (G-B06): active | rejected + след отклонения.
    status: str = "active"
    rejected_by: uuid.UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None


# Псевдоним для роутов — GoalProposalRead = GoalProposal
GoalProposalRead = GoalProposal


class GoalProposalApprove(BaseModel):
    """DTO для утверждения предложения цели.

    ГИП может править перед утверждением.
    """

    formulation: str = Field(..., min_length=1, max_length=1000)
    deadline: date | None = None
    priority: int | None = None
    premise_ids: list[uuid.UUID] = Field(default_factory=list)
    #: Идентификатор предложения для следа «утверждено из предложения».
    proposal_id: uuid.UUID | None = None
