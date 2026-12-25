"""DTO BFF-маршрутов конструктора агентов (`/api/agent-builder/*`).

Запросы строгие (`extra="forbid"`): проект/инициатор/контекст задаются
сервером из пути и `get_current_user`, подмена из тела отвергается (422).
Ответы — обёртки с `extra="allow"`: поля СОД проходят без изменений
(`schema_version`, `graph`, `run`, ...), но не могут вернуть токен —
адаптер его в ответы не помещает.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.src.domain.ports.agent_builder_port import (
    AGENT_BUILDER_SCHEMA_VERSION,
)


class AgentBuilderGraphCreateRequest(BaseModel):
    """`POST .../graphs` → `POST graphs/` СОД."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    mode: str | None = None
    graph: dict[str, Any]


class AgentBuilderGraphUpdateRequest(BaseModel):
    """`PUT .../graphs/{graph_id}` → `PUT graphs/{id}/` СОД."""

    model_config = ConfigDict(extra="forbid")

    graph_json: dict[str, Any]
    base_version: int = Field(ge=1)


class AgentBuilderValidateRequest(BaseModel):
    """`POST .../validate` → `POST validate/` СОД (без сохранения)."""

    model_config = ConfigDict(extra="forbid")

    graph_json: dict[str, Any]


class AgentBuilderRunCreateRequest(BaseModel):
    """`POST .../runs`: граф/версия и вход; контекст подставляет сервер."""

    model_config = ConfigDict(extra="forbid")

    graph_version: int | None = Field(default=None, ge=1)
    # К7: `graph` — номер (id) графа, целое число (как `IntegerField` СОД).
    graph: int | None = Field(default=None, ge=1)
    version: int | None = Field(default=None, ge=1)
    input: dict[str, Any] = Field(default_factory=dict)

    @field_validator("graph", "version", "graph_version", mode="before")
    @classmethod
    def _reject_bool_selector(cls, value: Any) -> Any:
        """`bool` — подкласс `int`, но СОД К7 его отвергает (`_is_int`)."""
        if isinstance(value, bool):
            raise ValueError("селектор версии графа должен быть целым числом")
        return value

    @model_validator(mode="after")
    def _exactly_one_graph(self) -> AgentBuilderRunCreateRequest:
        by_version = self.graph_version is not None
        by_pair = self.graph is not None and self.version is not None
        if by_version == by_pair:
            raise ValueError(
                "укажите graph_version или пару graph + version "
                "(и только что-то одно)"
            )
        return self


class AgentBuilderResumeRequest(BaseModel):
    """Решение HITL: `approve`/`reject`/`edit` (+ `data`, `comment`)."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "edit"]
    data: dict[str, Any] | None = None
    comment: str | None = Field(default=None, max_length=500)


class AgentBuilderCancelRequest(BaseModel):
    """Тело отмены необязательно; лишние поля не принимаются."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# Ответы (payload СОД проходит без изменений)
# --------------------------------------------------------------------------


class AgentBuilderEnvelope(BaseModel):
    """Базовый конверт успешного ответа К7."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = AGENT_BUILDER_SCHEMA_VERSION


class AgentBuilderGraphListResponse(AgentBuilderEnvelope):
    graphs: list[dict[str, Any]] = Field(default_factory=list)
    count: int = 0


class AgentBuilderGraphResponse(AgentBuilderEnvelope):
    graph: dict[str, Any] = Field(default_factory=dict)
    version: int | None = None


class AgentBuilderTemplateListResponse(AgentBuilderEnvelope):
    templates: list[dict[str, Any]] = Field(default_factory=list)
    count: int = 0


class AgentBuilderValidateResponse(AgentBuilderEnvelope):
    valid: bool = False
    errors: list[Any] = Field(default_factory=list)
    warnings: list[Any] = Field(default_factory=list)


class AgentBuilderRunResponse(AgentBuilderEnvelope):
    run: dict[str, Any] = Field(default_factory=dict)


class AgentBuilderRunListResponse(AgentBuilderEnvelope):
    runs: list[dict[str, Any]] = Field(default_factory=list)
    count: int = 0


class AgentBuilderEventsResponse(AgentBuilderEnvelope):
    run_id: Any = None
    status: str | None = None
    is_terminal: bool = False
    events: list[dict[str, Any]] = Field(default_factory=list)
    next_after_seq: int = 0
    has_more: bool = False


class AgentBuilderTraceResponse(AgentBuilderEnvelope):
    run_id: Any = None


class AgentBuilderMetaResponse(BaseModel):
    """`GET /api/agent-builder/meta` — доступен ли раздел «Агенты»."""

    enabled: bool
    schema_version: str = AGENT_BUILDER_SCHEMA_VERSION


class AgentBuilderErrorResponse(BaseModel):
    """Конверт ошибки BFF: без стека, токенов и внутренних деталей СОД."""

    detail: str
    code: str
    issues: list[Any] | None = None
    reason: str | None = None
