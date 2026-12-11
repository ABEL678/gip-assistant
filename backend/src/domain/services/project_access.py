"""Политика доступа к проекту по членству (шаг R2.3, решение D2).

Единственный источник правила «кто видит проект»: администратор — любой
проект, остальные — только тот, где у них есть строка `project_members`.
Адаптер (`adapters/api/access.py::_project`) и роуты спайна
(`routes/spine.py::_ensure_stage_access`) вызывают эту политику, а не
повторяют условие: до R2.x inline-копий было две.

Политика **чистая**: членство приходит аргументом, домен сам в БД не ходит
(правило «домен без I/O»). Чтение `project_members` — обязанность вызывающего
слоя, который передаёт `None`, если строки членства нет.

Привилегия администратора здесь — роль `ADMIN` (`User.is_administrator`),
флаг `is_admin` не читается. `projects.owner_user_id` в решении об доступе
**не участвует** (deprecated, решение D2): владелец проекта видит его не
потому, что он владелец, а потому, что двойная запись (правило П-1) создала
ему членство `role_in_project='gip'`. Синхронность колонки и членства
обеспечивает `ProjectService`, а не эта политика.

Fail-closed (правило П-3): нет членства — нет доступа. Вызывающий слой
отвечает на отказ **404**, а не 403, чтобы не раскрывать существование
чужого проекта (ср. `adapters/api/access.py::_project`).
"""

from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User


class AccessDeniedError(Exception):
    """У пользователя нет членства в проекте и он не администратор."""


def can_access_project(
    project: Project,
    user: User,
    membership: ProjectMember | None,
) -> bool:
    """Администратор — любой проект; иначе только проект со своим членством.

    `membership` — строка `project_members` пары «проект + пользователь»;
    `None` означает «членства нет» и даёт отказ (fail-closed). Проект
    принимается аргументом ради единого сообщения об отказе и явной связи
    решения с объектом; из самого проекта правило больше ничего не читает.
    """
    if user.is_administrator():
        return True
    return membership is not None


def ensure_access(
    project: Project,
    user: User,
    membership: ProjectMember | None,
) -> None:
    """Бросает AccessDeniedError, если доступа к проекту нет."""
    if not can_access_project(project, user, membership):
        raise AccessDeniedError(f"Нет доступа к проекту {project.id}")
