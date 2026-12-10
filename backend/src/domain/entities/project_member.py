"""Доменная сущность ProjectMember (членство пользователя в проекте)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import ProjectMemberRole


class ProjectMemberNotFoundError(Exception):
    """Членство в проекте не найдено (роуты отображают в 404)."""


class ProjectMemberSectionConflictError(Exception):
    """Раздел нельзя закрепить за участником (доменное правило, не ошибка БД).

    Возникает, когда раздел принадлежит **другому** проекту (подзадача R1.4,
    план §2.2): составной FK в БД такую связь тоже отверг бы
    (`IntegrityError`), но вызывающий слой должен получить 409 с понятной
    причиной, а не 500.
    """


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
