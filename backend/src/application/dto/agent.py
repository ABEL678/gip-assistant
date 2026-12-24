"""DTO для агентов (6.12e, агент RFI).

Проекция данных агента (DOMAIN.md §9.2.1): наружу отдаётся только то, что
нужно для контроля просрочки и журнала, — без полных текстов и связей.
"""

import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.src.application.dto.rfi import RfiCreate
from backend.src.domain.value_objects.enums import (
    RfiEscalationProposalStatus,
    RfiState,
)
from backend.src.domain.value_objects.mcp_security import (
    ToolCallDecision,
    ToolCallStatus,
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


#: Начальные состояния RFI, допустимые для агента через gateway. Агент не
#: может создать RFI сразу escalated/closed/answered/registered/sent: такие
#: состояния достигаются только человеческим контуром (PATCH) или
#: подтверждением эскалации ГИП/ADMIN (confirm).
GATEWAY_RFI_INITIAL_STATES = frozenset({RfiState.OPEN})


class GatewayRfiCreate(RfiCreate):
    """Тело `POST /api/agent-gateway/rfis`: `RfiCreate` + `project_id`.

    Поля RFI — один в один `RfiCreate` (тот же DTO, что у пользовательского
    роута `create_rfi`). Отличие только в транспорте: у gateway-роута нет
    path-параметра `project_id` (путь `/rfis`, не `/projects/{id}/rfis`),
    поэтому проект передаётся в теле.

    `rfi_state` для агента сужен: None/`open` → `open`; любое другое
    состояние (escalated/closed/answered/registered/sent) — ошибка валидации
    (422) до вызова сервиса. Человеческие роуты (`POST /projects/{id}/rfis`,
    `PATCH /rfis/{id}`) это ограничение не затрагивает.
    """

    project_id: UUID

    @field_validator("rfi_state")
    @classmethod
    def _only_initial_state(cls, value: RfiState | None) -> RfiState:
        """Агент создаёт RFI только в `open`; иное состояние — ошибка 422."""
        if value is None:
            return RfiState.OPEN
        if value not in GATEWAY_RFI_INITIAL_STATES:
            raise ValueError(
                "агент может создать RFI только в состоянии open; "
                f"получено {value.value if isinstance(value, RfiState) else value!r}"
            )
        return RfiState.OPEN


class GatewayNotificationCreate(BaseModel):
    """Тело `POST /api/agent-gateway/agent-log` (tool `send_notification`)."""

    project_id: UUID | None = None
    entity_type: str | None = None
    entity_id: UUID | None = None
    message: str = ""


_SAFE_CODE = r"^[A-Za-z0-9_.:-]+$"
# G-B12: required_scope может быть списком через запятую (rfi:read,agentlog:read).
_SAFE_SCOPE_LIST = r"^[A-Za-z0-9_.:,-]+$"
_SAFE_ARG_KEYS = frozenset(
    {
        "project_id",
        "include_log",
        "title",
        "rfi_cause_decision_id",
        "rfi_cause_goal_id",
        "rfi_due_date",
        "rfi_state",
        "deadline",
        "assignee_id",
        "is_complex",
        "entity_type",
        "entity_id",
        "message",
    }
)
_SAFE_ARG_KEY_RE = re.compile(r"^arg_\d+$")


class ArgumentSummaryItem(BaseModel):
    """Безопасная сводка одного аргумента: тип/длина/хэш, без значения."""

    model_config = ConfigDict(extra="forbid")

    type: str = Field(max_length=20, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    length: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class ToolCallLogCreate(BaseModel):
    """Тело `POST /api/agent-gateway/tool-calls` (доверенный collector).

    Сырых аргументов (`title`/`message`/текст RFI) здесь нет по контракту:
    только объём, хэш и сводка «тип/длина/хэш». Лишние поля запрещены.
    """

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64, pattern=_SAFE_CODE)
    correlation_id: str | None = Field(
        default=None, max_length=64, pattern=_SAFE_CODE
    )
    subject_id: UUID | None = None
    subject_name: str | None = Field(default=None, max_length=100)
    token_jti: UUID | None = None
    project_id: UUID | None = None
    profile: str | None = Field(
        default=None, max_length=50, pattern=_SAFE_CODE
    )
    tool: str = Field(min_length=1, max_length=100, pattern=_SAFE_CODE)
    scopes: list[str] = Field(default_factory=list, max_length=32)
    # G-B12: gateway для include_log=True передаёт список scope через запятую
    # ("rfi:read,agentlog:read"); запятая — разделитель безопасных кодов, а не
    # сырые данные. Без неё collector отвечал 422 и durable-запись терялась.
    required_scope: str | None = Field(
        default=None, max_length=64, pattern=_SAFE_SCOPE_LIST
    )
    decision: ToolCallDecision
    status: ToolCallStatus
    duration_ms: int = Field(default=0, ge=0, le=86_400_000)
    argument_bytes: int = Field(default=0, ge=0, le=10_000_000)
    argument_hash: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    argument_summary: dict[str, ArgumentSummaryItem] | None = None
    error_code: str | None = Field(
        default=None, max_length=64, pattern=_SAFE_CODE
    )
    reason: str | None = Field(default=None, max_length=255, pattern=_SAFE_CODE)

    @field_validator("argument_summary")
    @classmethod
    def _summary_keys_only_safe(cls, value):
        """Имена полей сводки — только известные аргументы или arg_N."""
        if value is None:
            return value
        if len(value) > 64:
            raise ValueError("too many argument summary keys")
        for key in value:
            if key not in _SAFE_ARG_KEYS and not _SAFE_ARG_KEY_RE.match(key):
                raise ValueError("unsafe argument summary key")
        return value


class ToolCallLogRead(ToolCallLogCreate):
    """Запись durable-журнала Tool, сохранённая в БД."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
