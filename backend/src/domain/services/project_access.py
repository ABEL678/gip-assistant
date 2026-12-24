"""Политика доступа к проекту: членство + организация (шаг R2.3, G-B07).

Единственный источник правила «кто видит проект»:

* `ADMIN` — любой проект (глобальная роль владельца, см. ниже);
* иначе организация актора и организация проекта обязаны быть заданы и
  совпадать (fail-closed: `NULL` у любой стороны — отказ, а не «все
  компании»);
* при совпадении организации доступ даёт строка `project_members` **или**
  глобальная роль `ORG_HEAD` (руководитель своей организации — все проекты
  своей организации, без отдельного членства).

Адаптер (`adapters/api/access.py::_project`) и роуты спайна
(`routes/spine.py::_ensure_project_access`) вызывают эту политику, а не
повторяют условие: до R2.x inline-копий было две.

Политика **чистая**: членство и организации приходят из сущностей/аргумента,
домен сам в БД не ходит (правило «домен без I/O»). Чтение `project_members` —
обязанность вызывающего слоя, который передаёт `None`, если строки членства
нет.

Привилегия администратора здесь — роль `ADMIN` (`User.is_administrator`),
флаг `is_admin` не читается. `ADMIN` — **глобальная** роль: она не ограничена
организацией (существующая матрица владельца, `ROLE_OPERATIONS`: `ADMIN` —
полный доступ; bootstrap-администратор может не иметь организации). Это
осознанное исключение из организационной границы, а не побочный эффект:
сужать `ADMIN` до своей организации — отдельное решение владельца (риск:
администратор без организации видит все проекты). Для остальных ролей
`organization_id = NULL` у пользователя или проекта — отказ.

`projects.owner_user_id` в решении об доступе **не участвует** (deprecated,
решение D2): владелец проекта видит его не потому, что он владелец, а потому,
что двойная запись (правило П-1) создала ему членство `role_in_project='gip'`.
Синхронность колонки и членства обеспечивает `ProjectService`, а не эта
политика.

Fail-closed (правило П-3): нет членства — нет доступа. Вызывающий слой
отвечает на отказ **404**, а не 403, чтобы не раскрывать существование
чужого проекта (ср. `adapters/api/access.py::_project`).
"""

from uuid import UUID

from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole


class AccessDeniedError(Exception):
    """У пользователя нет доступа к проекту (организация/членство/роль)."""


def same_organization(project: Project, organization_id: UUID | None) -> bool:
    """Организация актора/субъекта совпадает с организацией проекта.

    Fail-closed (G-B07): `NULL` с любой стороны — не «все компании», а отказ.
    Обе величины уже прочитаны из БД вызывающим слоем; здесь только сравнение.
    """
    return (
        organization_id is not None
        and project.organization_id is not None
        and organization_id == project.organization_id
    )


def can_access_project(
    project: Project,
    user: User,
    membership: ProjectMember | None,
) -> bool:
    """Администратор — любой проект; иначе своя организация + членство/ORG_HEAD.

    `membership` — строка `project_members` пары «проект + пользователь»;
    `None` означает «членства нет». `ADMIN` допускается всегда (глобальная
    роль, см. docstring модуля), остальные роли обязаны иметь заданную
    организацию, совпадающую с организацией проекта (`NULL` → отказ).
    `ORG_HEAD` своей организации видит её проекты и без строки членства.
    """
    if user.is_administrator():
        return True
    if not same_organization(project, user.organization_id):
        return False
    if membership is not None:
        return True
    return user.role == UserRole.ORG_HEAD


def ensure_access(
    project: Project,
    user: User,
    membership: ProjectMember | None,
) -> None:
    """Бросает AccessDeniedError, если доступа к проекту нет."""
    if not can_access_project(project, user, membership):
        raise AccessDeniedError(f"Нет доступа к проекту {project.id}")
