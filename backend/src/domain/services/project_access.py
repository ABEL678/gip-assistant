"""Политика доступа к проекту по владельцу (шаг 6.1, подключена в R2.x).

Единственный источник правила «кто видит проект»: администратор — любой
проект, остальные — только свой (`project.owner_user_id`). Адаптер
(`adapters/api/access.py::_project`) и роуты спайна
(`routes/spine.py::_ensure_stage_access`) вызывают эту политику, а не
повторяют условие: до R2.x inline-копий было две, и они читали легаси-флаг
`users.is_admin` вместо роли.

Привилегия администратора здесь — роль `ADMIN` (`User.is_administrator`),
флаг `is_admin` не читается. Переезд правила на членство в проекте — шаг R2.3;
до него семантика прежняя (владелец колонки).
"""

from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User


class AccessDeniedError(Exception):
    """Пользователь не является владельцем проекта и не администратор."""


def can_access_project(project: Project, user: User) -> bool:
    """Admin — любой проект; иначе только свой (owner_user_id)."""
    if user.is_administrator():
        return True
    return project.owner_user_id is not None and project.owner_user_id == user.id


def ensure_access(project: Project, user: User) -> None:
    """Бросает AccessDeniedError для чужого проекта."""
    if not can_access_project(project, user):
        raise AccessDeniedError(
            f"Нет доступа к проекту {project.id}"
        )
