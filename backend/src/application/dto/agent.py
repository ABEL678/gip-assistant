"""DTO для агентов (6.12e, агент RFI).

Проекция данных агента (DOMAIN.md §9.2.1): наружу отдаётся только то, что
нужно для контроля просрочки и журнала, — без полных текстов и связей.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.application.dto.rfi import RfiCreate
from backend.src.domain.value_objects.enums import RfiState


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


class RfiAgentRunRead(BaseModel):
    """Итог ручного запуска агента RFI."""

    project_id: UUID
    agent_name: str
    checked: int
    escalated: list[RfiAgentEscalatedRead] = Field(default_factory=list)
    failed: list[UUID] = Field(default_factory=list)
    log_id: UUID | None = None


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
    """Тело `POST /api/agent-gateway/agent-log` (tool `send_notification`).

    `project_id` обязателен (R2, долг 4.3(а)): запись `AgentLog` без проекта
    не создаётся, а проект обязан входить в проекты-периметр сервисного
    токена (клейм `projects`) — иначе 403 до записи в БД.
    """

    project_id: UUID
    entity_type: str | None = None
    entity_id: UUID | None = None
    message: str = ""
