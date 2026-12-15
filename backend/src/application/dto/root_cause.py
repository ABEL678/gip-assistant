"""DTO дерева причин, корректирующих действий и разбора цикла (пакет 2).

Пакет 2 плана `docs/tasks/management_methods_plan.md`, онтология DOMAIN
§6.1–§6.2. Схемы повторяют доменные сущности 1:1 — вычислений здесь нет.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    CorrectiveActionState,
)


class RootCauseNodeCreate(BaseModel):
    """Тело POST /api/projects/{project_id}/root-causes."""

    source_type: CauseSourceType
    source_id: uuid.UUID
    source_key: str | None = Field(default=None, max_length=100)
    parent_id: uuid.UUID | None = None
    text: str = Field(min_length=1, max_length=1000)
    category: str | None = Field(default=None, max_length=50)


class RootCauseNodeRead(BaseModel):
    """Узел дерева причин в ответе."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    source_type: CauseSourceType
    source_id: uuid.UUID
    source_key: str | None = None
    parent_id: uuid.UUID | None = None
    text: str
    category: str | None = None
    is_root_cause: bool
    depth: int
    created_by: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RootCauseTreeRead(BaseModel):
    """Дерево причин одного факта: плоский список узлов (иерархия по parent_id)."""

    project_id: uuid.UUID
    source_type: CauseSourceType
    source_id: uuid.UUID
    source_key: str | None = None
    nodes: list[RootCauseNodeRead] = Field(default_factory=list)


class CorrectiveActionCreate(BaseModel):
    """Тело POST /api/projects/{project_id}/corrective-actions."""

    root_cause_node_id: uuid.UUID | None = None
    release_stage_id: uuid.UUID | None = None
    formulation: str = Field(min_length=1, max_length=1000)


class CorrectiveActionApprove(BaseModel):
    """Тело POST /api/corrective-actions/{action_id}/approve."""

    target: Literal["goal", "task"]


class CorrectiveActionRead(BaseModel):
    """Корректирующее действие в ответе."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    root_cause_node_id: uuid.UUID | None = None
    release_stage_id: uuid.UUID | None = None
    formulation: str
    state: CorrectiveActionState
    linked_goal_id: uuid.UUID | None = None
    linked_task_id: uuid.UUID | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class K4FactsRead(BaseModel):
    """Последний снимок К4 (факты этапа от СОД)."""

    model_config = ConfigDict(from_attributes=True)

    payload_version: str
    received_at: datetime | None = None
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None
    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    burnup: list[dict] = Field(default_factory=list)
    data_state: str | None = None


class CoverageFactsRead(BaseModel):
    """Последний отчёт о покрытии разделов К3 (снимок этапа)."""

    model_config = ConfigDict(from_attributes=True)

    payload_version: str
    received_at: datetime | None = None
    coverage_applied: bool
    section_scope: list[str] | None = None
    uncovered_sections: list[str] = Field(default_factory=list)
    out_of_scope_waves: int | None = None


class OutcomeFactsRead(BaseModel):
    """Агрегаты протоколов предъявления К5."""

    model_config = ConfigDict(from_attributes=True)

    total: int = 0
    accepted: int = 0
    accepted_with_remarks: int = 0
    rejected: int = 0
    remarks_total: int = 0
    remarks_by_severity: dict[str, int] = Field(default_factory=dict)


class CycleReviewRead(BaseModel):
    """Разбор цикла этапа: факты Check + корректирующие действия Act."""

    release_stage_id: uuid.UUID
    project_id: uuid.UUID
    k4: K4FactsRead | None = None
    coverage: CoverageFactsRead | None = None
    outcomes: OutcomeFactsRead
    corrective_actions: list[CorrectiveActionRead] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)
