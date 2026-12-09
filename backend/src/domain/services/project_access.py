"""Политика доступа к проекту по владельцу (шаг 6.1)."""

from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User


class AccessDeniedError(Exception):
    """Пользователь не является владельцем проекта и не администратор."""


def can_access_project(project: Project, user: User) -> bool:
    """Admin — любой проект; иначе только свой (owner_user_id)."""
    if user.is_admin:
        return True
    return project.owner_user_id is not None and project.owner_user_id == user.id


def ensure_access(project: Project, user: User) -> None:
    """Бросает AccessDeniedError для чужого проекта."""
    if not can_access_project(project, user):
        raise AccessDeniedError(
            f"Нет доступа к проекту {project.id}"
        )
