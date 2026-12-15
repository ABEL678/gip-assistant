"""DTO для Task."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import TaskStatus


class TaskBase(BaseModel):
    """Общие поля задачи."""

    title: str = Field(..., min_length=1, max_length=500)
    description: str | None = None
    deadline: date | None = None
    #: Приоритет 1–5 (шаг 1.1 плана методик); `None` — не задан.
    priority: int | None = Field(default=None, ge=1, le=5)
    section_code: str | None = Field(default=None, max_length=50)
    to_section_code: str | None = Field(default=None, max_length=50)
    assignee_id: uuid.UUID | None = None
    is_complex: bool = False


class TaskCreate(TaskBase):
    """Создание задачи (POST /api/projects/{id}/tasks)."""

    project_id: uuid.UUID


class TaskUpdate(BaseModel):
    """Частичное обновление (PATCH /api/tasks/{id})."""

    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    status: TaskStatus | None = None
    deadline: date | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    section_code: str | None = Field(default=None, max_length=50)
    to_section_code: str | None = Field(default=None, max_length=50)
    assignee_id: uuid.UUID | None = None
    sort_order: int | None = None
    is_complex: bool | None = None


class TaskRead(TaskBase):
    """Чтение задачи (GET /api/tasks/{id}).

    `status=None` — статус строки не распознан (терпимое чтение, решение
    владельца M-3): фактический код приходит в `status_raw`, ответ не падает.
    У здоровой строки `status` заполнен, `status_raw` — `null`. Поля DTO
    **аддитивны**: `status_raw` появилось правкой по вердикту аудита пакета
    «долг №2», форма ответа не ломается.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    #: `None` здесь — значение, а не отсутствие поля: умолчания нет, поэтому
    #: забытое при маппинге поле падает валидацией, а не отдаётся молча как
    #: `null` (N-6 повторной проверки аудита).
    status: TaskStatus | None
    #: Фактический код нераспознанного статуса (`null` у здоровой строки).
    status_raw: str | None
    #: Приоритет 1–5; `null` — не задан (поле additive, шаг 1.1).
    priority: int | None
    sort_order: int
    source: str
    is_complex: bool
    created_at: datetime
    updated_at: datetime


class CrossTaskTaskRead(TaskRead):
    """Задача в контексте пары матрицы (с вычисленной просрочкой)."""

    overdue_days: int = Field(
        default=0,
        description="Сколько дней просрочена (0 если не просрочена)",
    )
    days_until_deadline: int | None = Field(
        default=None,
        description="Сколько дней до дедлайна (отрицательно если просрочено)",
    )
