"""DTO управленческих решений и синхронизации спайна (шаг 5.2)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineContract,
)


class GoalCandidateIn(BaseModel):
    """Кандидат цели цикла в запросе sync (подтверждение ГИПом)."""

    formulation: str = Field(..., min_length=10, max_length=500)
    approved_by: UUID
    approved_at: datetime


class ReleaseStageSyncRequest(BaseModel):
    """Утвердить и отправить состав/рамку этапа (действие ГИПа)."""

    contracts: list[SpineContract] = Field(
        default_factory=lambda: [SpineContract.K1, SpineContract.K2]
    )
    goal_candidate: GoalCandidateIn | None = None
    force: bool = False


class SpineSyncResult(BaseModel):
    """Результат sync: статусы по контрактам + очередь/диагностика.

    `outcome`/`message`/`unknown_section_codes` — разбор отказа СОД по области
    этапа (пакет Г9, §5.2.1): при `outcome="unknown_sections"` поле `message`
    содержит человеческое «обновите состав (К0-a) и повторите», а роут отвечает
    `409` тем же телом. Успешная синхронизация оставляет их пустыми — новые
    поля необязательные, прежние клиенты от них не зависят.
    """

    status: str
    k1_status: str | None = None
    k2_status: str | None = None
    outbox_ids: list[UUID] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)
    skipped: bool = False
    outcome: str | None = None
    message: str | None = None
    unknown_section_codes: list[str] = Field(default_factory=list)


class ManagementDecisionCreate(BaseModel):
    project_id: UUID
    release_stage_id: UUID
    formulation: str = Field(..., min_length=10, max_length=1000)
    basis: ManagementDecisionBasis
    basis_ref: str | None = Field(default=None, max_length=300)


class ManagementDecisionStatusUpdate(BaseModel):
    """Ручной переход: implemented / verified (только вперёд)."""

    status: str = Field(..., pattern="^(implemented|verified)$")
    #: Основание перехода (G-B06, необязательно).
    reason: str | None = Field(default=None, max_length=2000)


class ImplementationPlanItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    implementation_plan_id: UUID
    backlog_item_id: UUID
    plan_start_date: date
    plan_end_date: date
    man_hours: Decimal
    dod_criteria: list[str] = Field(default_factory=list)
    priority: int | None = None
    order_index: int = 0


class ImplementationPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    management_decision_id: UUID
    version: int
    status: ImplementationPlanStatus
    payload_version: str
    sent_at: datetime | None = None
    last_error: str | None = None
    items: list[ImplementationPlanItemRead] = Field(default_factory=list)


class ManagementDecisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    release_stage_id: UUID
    formulation: str
    rationale: str | None = None
    basis: ManagementDecisionBasis
    basis_ref: str | None = None
    status: ManagementDecisionStatus
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    sent_at: datetime | None = None
    implemented_at: datetime | None = None
    verified_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
