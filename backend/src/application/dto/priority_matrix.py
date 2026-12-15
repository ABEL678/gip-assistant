"""DTO read-only проекции Эйзенхауэра (пакет 1, шаг 1.4 плана методик).

Ручного ввода квадранта нет: каждое поле — проекция существующих данных
(`priority`, `deadline`, блокирующий RFI, связь с целью высокого приоритета).
"""

import uuid
from datetime import date

from pydantic import BaseModel, Field

from backend.src.domain.value_objects.enums import PriorityQuadrant


class PriorityMatrixEntryRead(BaseModel):
    """Одна задача в проекции важности/срочности."""

    task_id: uuid.UUID
    title: str
    importance: bool
    urgency: bool
    quadrant: PriorityQuadrant
    priority: int | None = None
    deadline: date | None = None
    reasons: list[str] = Field(default_factory=list)


class PriorityMatrixRead(BaseModel):
    """Матрица проекта: записи и использованные пороги (объяснимость)."""

    project_id: uuid.UUID
    urgent_working_days: int
    entries: list[PriorityMatrixEntryRead] = Field(default_factory=list)
