"""Read-модели страницы релиз-этапа для ГИПа (шаг 5.3).

Внутренние UUID допустимы: это URL/ключи ГИП-интерфейса, а не обмен с СОД
(§4 плана). Текста UI они не показывают.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.application.dto.decision import DecisionRead
from backend.src.application.dto.spine import ReleaseStageRead
from backend.src.application.dto.spine_pull import (
    BacklogItemRfiLinkRead,
    PresentationOutcomeRead,
    StageProgressRead,
)
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    IncrementStatus,
    MilestoneType,
    PresentationOutcomeStatus,
)


class BacklogItemOverviewRead(BaseModel):
    """Строка элемента состава работ: последний статус/исход/RFI-SLA."""

    id: UUID
    formulation: str
    section_code: str
    estimate_norm_hours: Decimal
    priority: int
    order_index: int
    state: BacklogItemState
    external_id: str | None = None
    increment_external_id: str | None = None
    increment_status: IncrementStatus | None = None
    presentation_outcome: PresentationOutcomeStatus | None = None
    remarks_count: int = 0
    rfi_links: list[BacklogItemRfiLinkRead] = Field(default_factory=list)
    rfi_sla_overdue: bool = False


class ReleaseStageMilestoneRead(BaseModel):
    """Веха релиз-этапа в обзоре."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    formulation: str
    milestone_type: MilestoneType
    planned_date: date | None = None
    actual_date: date | None = None


class ReleaseStageOverviewRead(BaseModel):
    """Агрегат страницы этапа: вехи, элементы, факты К3/К4/К5, решения."""

    stage: ReleaseStageRead
    milestones: list[ReleaseStageMilestoneRead] = Field(default_factory=list)
    backlog_items: list[BacklogItemOverviewRead] = Field(default_factory=list)
    progress: list[StageProgressRead] = Field(default_factory=list)
    latest_k4: StageProgressRead | None = None
    presentations: list[PresentationOutcomeRead] = Field(default_factory=list)
    decisions: list[DecisionRead] = Field(default_factory=list)
    rfi_links: list[BacklogItemRfiLinkRead] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)
    # Прогноз приёмки — факт СОД (К4), не расчёт ассистента.
    forecast_source: str = "sod"
    generated_at: datetime | None = None
