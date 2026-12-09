"""DTO для моделей состава работ и спайна (шаг 5.1, пакеты 7.1/7.2).

Внутренние UUID не сериализуются как идентификаторы обмена (§4 плана):
единственный идентификатор обмена — `ExternalIdLinkRead.external_id`,
поэтому `ExternalIdLinkRead` не содержит `object_id`.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    ExternalIdObjectType,
    ExternalIdSource,
    MilestoneType,
    ReleaseStageStatus,
    SpineCallStatus,
    SpineContract,
    SpineDirection,
    StageType,
)


class ReleaseStageCreate(BaseModel):
    project_id: UUID
    name: str = Field(..., min_length=1, max_length=300)
    stage: StageType
    status: ReleaseStageStatus = ReleaseStageStatus.PLAN
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    section_codes: list[str] = Field(default_factory=list)
    result_ids: list[UUID] = Field(default_factory=list)


class ReleaseStageRead(ReleaseStageCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime


class ReleaseStageMilestoneCreate(BaseModel):
    release_stage_id: UUID
    formulation: str = Field(..., min_length=1, max_length=500)
    milestone_type: MilestoneType
    planned_date: date | None = None
    actual_date: date | None = None


class ReleaseStageMilestoneRead(ReleaseStageMilestoneCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime


class BacklogItemCreate(BaseModel):
    project_id: UUID
    release_stage_id: UUID
    formulation: str = Field(..., min_length=1, max_length=1000)
    estimate_norm_hours: Decimal = Field(..., ge=0)
    priority: int = Field(..., ge=1, le=5)
    section_code: str = Field(..., min_length=1, max_length=20)
    order_index: int = Field(default=0, ge=0)
    state: BacklogItemState = BacklogItemState.DRAFT
    source_decision_id: UUID | None = None


class BacklogItemRead(BacklogItemCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    premise_ids: list[UUID] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ExternalIdLinkRead(BaseModel):
    """Реестр external_id для контура обмена — без внутренних UUID.

    `object_id` намеренно отсутствует: идентификатор обмена — только
    `external_id` (§4 плана, тест `test_external_id_link_no_uuid_export`).
    """

    model_config = ConfigDict(from_attributes=True)

    object_type: ExternalIdObjectType
    source: ExternalIdSource
    external_id: str
    payload_version: str
    is_active: bool
    created_at: datetime | None = None


class SpineCallLogRead(BaseModel):
    """Журнал вызовов спайна; `external_ids` — без внутренних UUID."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contract: SpineContract
    direction: SpineDirection
    status: SpineCallStatus
    external_ids: list[str] = Field(default_factory=list)
    duration_ms: int | None = None
    error: str | None = None
    payload_version: str | None = None
    http_status: int | None = None
    request_id: str | None = None
    created_at: datetime
    updated_at: datetime
