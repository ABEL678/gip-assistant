"""DTO состава проекта: участники и владелец (шаг R2.5).

Ответ отдаёт поля самой строки членства — `id`, `project_id`, `user_id`,
`role_in_project`, метки времени. Разворачивание «участник → ФИО/email» и
дисциплины участника (`project_member_sections`) — отдельный шаг: там нужен
список разделов в ответе (§R2.5 плана), а не здесь.

`email` в добавлении — адрес **существующего** пользователя: учётки создаёт
API пользователей (`POST /api/users`, R2.7). Поэтому `EmailStr` (нужна
`email-validator`) не вводится: проверяется форма, а существование — сервисом.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.src.domain.value_objects.enums import ProjectMemberRole


class ProjectMemberAdd(BaseModel):
    """Добавление участника: email существующего пользователя + роль в проекте."""

    email: str = Field(
        ...,
        min_length=3,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+$",
        description="Email существующего пользователя",
    )
    role_in_project: ProjectMemberRole = ProjectMemberRole.OBSERVER


class ProjectMemberUpdate(BaseModel):
    """Смена роли участника в проекте (`PATCH .../members/{member_id}`)."""

    role_in_project: ProjectMemberRole


class ProjectOwnerUpdate(BaseModel):
    """Передача владения проектом (`PATCH /api/projects/{id}/owner`)."""

    new_owner_id: uuid.UUID


class ProjectMemberRead(BaseModel):
    """Участник проекта (строка `project_members`)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    role_in_project: ProjectMemberRole
    created_at: datetime | None = None
    updated_at: datetime | None = None
