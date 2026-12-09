"""DTO pull-контрактов К3/К4/К5 и приёма фактов (шаг 5.3).

Правило §0.3 п. 2 / §4 плана: внутренние UUID **не** выходят в ответах pull
и в payload обмена — идентификатор обмена только `external_id`.
Чтение ГИП-интерфейса (`release_stage.py`) UUID содержит: это URL интерфейса,
а не обмен с СОД.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.application.dto.decision import DecisionRead
from backend.src.application.dto.spine import SpineCallLogRead
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    IncrementStatus,
    PresentationOutcomeStatus,
    RfiState,
    SpineContract,
)


class SpinePullRequest(BaseModel):
    """Тело запроса pull (действие ГИПа)."""

    release_stage_id: UUID


class SpinePullResult(BaseModel):
    """Единый ответ pull-роутов: без UUID и без внутренних идентификаторов.

    `status`: `ok` (есть новые факты), `duplicate` (всё уже принято),
    `rejected` (отказ до записи; тело отдаётся с 422).
    """

    status: Literal["ok", "duplicate", "rejected"]
    contract: SpineContract
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = Field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


class StageProgressRead(BaseModel):
    """Снимок факта К3/К4 (append-only) для чтения ГИПом."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    release_stage_id: UUID
    contract: SpineContract
    external_id: str
    increment_status: IncrementStatus | None = None
    status_changed_at: datetime | None = None
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    burnup: list[dict[str, Any]] = Field(default_factory=list)
    increments: list[dict[str, Any]] = Field(default_factory=list)
    backlog_item_external_ids: list[str] = Field(default_factory=list)
    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_version: str
    received_at: datetime | None = None


class PresentationOutcomeRead(BaseModel):
    """Протокол предъявления К5 для чтения (замечания — как есть)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    release_stage_id: UUID
    external_id: str
    increment_external_id: str | None = None
    outcome: PresentationOutcomeStatus
    presented_at: datetime | None = None
    remarks: list[dict[str, Any]] = Field(default_factory=list)
    backlog_item_external_ids: list[str] = Field(default_factory=list)
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_version: str
    received_at: datetime | None = None
    decision: DecisionRead | None = None
    created_tasks: int = 0


class BacklogItemRfiLinkRead(BaseModel):
    """SLA-зависимость «элемент состава ↔ RFI» для чтения."""

    id: UUID
    backlog_item_id: UUID
    rfi_task_id: UUID
    sla_type: str
    affects_forecast: bool
    impact_days: int | None = None
    rfi_due_date: date | None = None
    rfi_state: RfiState | None = None
    is_overdue: bool = False


class BacklogItemRfiLinkCreate(BaseModel):
    """Тело запроса привязки RFI к элементу состава (действие ГИПа)."""

    rfi_task_id: UUID
    sla_type: str = Field(default="response", pattern="^(response|delivery|escalation)$")
    affects_forecast: bool = True
    impact_days: int | None = Field(default=None, ge=0, le=365)


class SpineHealthRead(BaseModel):
    """Health-панель спайна: очередь по статусам + последние вызовы."""

    outbox: dict[str, int] = Field(default_factory=dict)
    last_calls: list[SpineCallLogRead] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class SpinePullRejected(BaseModel):
    """Тело отказа pull (422): статус, контракт, диагностика; без UUID."""

    status: Literal["rejected"] = "rejected"
    contract: SpineContract
    diagnostics: list[str] = Field(default_factory=list)
