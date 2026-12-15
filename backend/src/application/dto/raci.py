"""DTO RACI-ролей задачи (пакет 1, шаг 1.2 плана методик).

Форма ответа аддитивна: `responsible_id` — существующий ответственный
(`tasks.assignee_id`, решение владельца Д1), `assignments` — роли A/C/I из
`raci_assignments`, `suggestions` — автопредложение по разделам ПП № 87 ×
участникам проекта (**не сохраняется** без утверждения: ГИП его подтверждает
через PUT).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import RaciObjectType, RaciRole


class RaciRoleInput(BaseModel):
    """Одна роль в теле PUT /api/tasks/{task_id}/roles."""

    model_config = ConfigDict(populate_by_name=True)

    role: RaciRole
    user_id: uuid.UUID | None = None
    section_code: str | None = Field(default=None, max_length=20)


class TaskRolesReplace(BaseModel):
    """Замена набора ролей задачи целиком (PUT)."""

    assignments: list[RaciRoleInput] = Field(default_factory=list)


class RaciAssignmentRead(BaseModel):
    """Строка `raci_assignments` в ответе."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    object_type: RaciObjectType
    object_id: uuid.UUID
    role: RaciRole
    user_id: uuid.UUID | None
    section_code: str | None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RaciProposalRead(BaseModel):
    """Автопредложение роли (не сохранено; ГИП утверждает через PUT)."""

    role: RaciRole
    user_id: uuid.UUID | None = None
    section_code: str | None = None
    reason: str


class TaskRolesRead(BaseModel):
    """Роли задачи: R (assignee) + A/C/I + автопредложение."""

    task_id: uuid.UUID
    project_id: uuid.UUID
    responsible_id: uuid.UUID | None = None
    assignments: list[RaciAssignmentRead] = Field(default_factory=list)
    suggestions: list[RaciProposalRead] = Field(default_factory=list)
