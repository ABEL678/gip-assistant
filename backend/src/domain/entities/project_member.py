"""Доменная сущность ProjectMember (членство пользователя в проекте)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import ProjectMemberRole


@dataclass
class ProjectMember:
    """Членство пользователя в проекте.

    Параллельно с `projects.owner_user_id` (deprecated, решение D2): владелец
    проекта пишется и в колонку, и строкой членства `role_in_project='gip'`.
    """

    project_id: UUID
    user_id: UUID
    role_in_project: ProjectMemberRole = ProjectMemberRole.OBSERVER
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
