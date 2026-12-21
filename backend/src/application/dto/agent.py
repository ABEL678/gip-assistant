"""DTO для агентов (6.12e, агент RFI).

Проекция данных агента (DOMAIN.md §9.2.1): наружу отдаётся только то, что
нужно для контроля просрочки и журнала, — без полных текстов и связей.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.application.dto.rfi import RfiCreate
from backend.src.domain.value_objects.enums import (
    RfiEscalationProposalStatus,
    RfiState,
)


class AgentLogRead(BaseModel):
    """Запись журнала агента."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_name: str
    actor_user_id: UUID | None = None
    project_id: UUID | None = None
    action: str
    entity_type: str | None = None
    entity_id: UUID | None = None
    result: str
    error: str | None = None
    evidence: dict[str, Any] | None = None
    created_at: datetime


class RfiOverdueRead(BaseModel):
    """Просроченный RFI в проекции агента: только идентификация и срок."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    title: str
    rfi_due_date: date
    rfi_state: RfiState | None = None


class RfiAgentEscalatedRead(BaseModel):
    """RFI, эскалированный агентом в этом запуске."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    rfi_state: RfiState | None = None


class RfiEscalationItemRead(BaseModel):
    """Пункт предложения эскалации RFI: основание и последствие."""

    model_config = ConfigDict(from_attributes=True)

    rfi_id: UUID
    title: str
    rfi_state: str | None = None
    rfi_due_date: str | None = None
    days_overdue: int = 0
    basis: str
    consequence: str
    cause_type: str | None = None
    cause_id: UUID | None = None


class RfiAgentRunRead(BaseModel):
    """Итог ручного запуска агента RFI (G-B05).

    Изменение поведения: `run` больше НЕ меняет `rfi_state` — он формирует
    предложение эскалации (`proposal_id`, `items` с основанием и
    последствием). Поля `escalated`/`failed` оставлены для совместимости
    формы ответа и всегда пусты: мутаций в запуске нет.
    """

    project_id: UUID
    agent_name: str
    checked: int
    #: "proposed" — предложение создано; "empty" — эскалировать нечего.
    status: str = "empty"
    proposal_id: UUID | None = None
    items: list[RfiEscalationItemRead] = Field(default_factory=list)
    escalated: list[RfiAgentEscalatedRead] = Field(default_factory=list)
    failed: list[UUID] = Field(default_factory=list)
    log_id: UUID | None = None


class RfiEscalationProposalRead(BaseModel):
    """Предложение эскалации RFI (G-B05) с решением человека."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    status: RfiEscalationProposalStatus
    items: list[RfiEscalationItemRead] = Field(default_factory=list)
    created_by: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    reason: str | None = None
    outcome: dict[str, Any] | None = None


# ---------- Gateway агента (шаг 4.3) ----------


class GatewayRfiCreate(RfiCreate):
    """Тело `POST /api/agent-gateway/rfis`: `RfiCreate` + `project_id`.

    Поля RFI — один в один `RfiCreate` (тот же DTO, что у пользовательского
    роута `create_rfi`). Отличие только в транспорте: у gateway-роута нет
    path-параметра `project_id` (путь `/rfis`, не `/projects/{id}/rfis`),
    поэтому проект передаётся в теле.
    """

    project_id: UUID


class GatewayNotificationCreate(BaseModel):
    """Тело `POST /api/agent-gateway/agent-log` (tool `send_notification`)."""

    project_id: UUID | None = None
    entity_type: str | None = None
    entity_id: UUID | None = None
    message: str = ""
