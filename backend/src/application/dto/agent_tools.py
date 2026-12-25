"""DTO сервисных инструментов GIP (`/api/agent-gateway/agent-tools/*`).

Пишущие вызовы (создание/изменение задачи) требуют `approval_id` в теле и
`Idempotency-Key` в заголовке; отсутствие — 422. Удаление задачи не
предоставляется. Тело строгое (`extra="forbid"`): проект берётся из пути и
привязки интеграции, а не из тела.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.src.domain.value_objects.enums import TaskStatus


class AgentToolProjectRead(BaseModel):
    """Проект GIP для агента: идентификатор, название, код, статус (стадия)."""

    id: UUID
    name: str
    code: str
    status: str | None = None


class AgentToolTaskRead(BaseModel):
    """Задача GIP в согласованной схеме инструмента."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    title: str
    description: str | None = None
    status: TaskStatus | None = None
    deadline: date | None = None


class AgentToolTaskCreate(BaseModel):
    """Создание задачи: `approval_id` обязателен (HITL-одобрение СОД)."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=20000)
    status: TaskStatus | None = None
    deadline: date | None = None


class AgentToolTaskUpdate(BaseModel):
    """Изменение задачи: `approval_id` + хотя бы одно поле из объёма."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=20000)
    status: TaskStatus | None = None
    deadline: date | None = None

    @model_validator(mode="after")
    def _changed_fields(self) -> AgentToolTaskUpdate:
        fields = self.model_fields_set - {"approval_id"}
        if not fields:
            raise ValueError(
                "нужно хотя бы одно поле: title, description, status, deadline"
            )
        if "title" in fields and self.title is None:
            raise ValueError("title не может быть null")
        if "status" in fields and self.status is None:
            raise ValueError("status не может быть null")
        return self

    def changes(self) -> dict[str, Any]:
        """Изменяемые поля (только явно переданные)."""
        return self.model_dump(exclude_unset=True, exclude={"approval_id"})
