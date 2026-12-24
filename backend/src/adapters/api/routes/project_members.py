"""Роуты управления составом проекта (шаг R2.5, блокер F-1 аудита).

До этого шага членство нельзя было выдать через HTTP: маршрутов состава не
существовало, `ProjectMemberServiceDep` (`dependencies.py`) был объявлен, но не
подключён ни к одному роутеру, а `ProjectService.change_owner` не был доступен
по HTTP. Единственным способом оставался `bootstrap_admin
--assign-legacy-projects`, отдававший все бесхозные проекты одному человеку
(`audit_gip_membership_isolation.md`, F-1).

Маршруты (все — под `AUTH_GUARDED` + `ROLE_GUARD`):

* `GET    /api/projects/{project_id}/members` — список участников;
* `POST   /api/projects/{project_id}/members` — добавить по email;
* `PATCH  /api/projects/{project_id}/members/{member_id}` — сменить роль;
* `DELETE /api/projects/{project_id}/members/{member_id}` — снять участника;
* `PATCH  /api/projects/{project_id}/owner` — передать владение проектом.

Две ступени прав, каждая на своём уровне:

1. **Изоляция** (`enforce_ownership`, `project_id` из пути): чужой проект —
   404 с телом «Объект не найден», как у остальных роутов.
2. **Матрица** (`Operation.MEMBERS`): запись состава открыта `ADMIN`, `GIP`,
   `ORG_HEAD`; `OBSERVER` читает список (`GET` → `Operation.READ`),
   `GROUP_LEAD` состав не меняет. Отказ — 403 «Недостаточно прав: …».
3. **Домен** (`ProjectMemberService._ensure_can_manage`): сужает `GIP` до
   своего проекта и `ORG_HEAD` — до проектов своей организации; без этого
   глобальная роль ГИПа давала бы менять состав чужого проекта, где он всего
   лишь участник.

Тела ошибок: 403 — `Недостаточно прав: <причина>`; 404 — `Объект не найден`
(членство/проект неразличимы с отказом изоляции); 409 — конфликт состава
(второй `gip`, понижение/снятие владельца). Смена владельца — 403/404/409 по
доменным ошибкам `ProjectService.change_owner`.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    NOT_FOUND_DETAIL,
    ROLE_GUARD,
    explicit_operation,
)
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    ProjectMemberServiceDep,
    ProjectServiceDep,
)
from backend.src.application.dto.project import ProjectRead
from backend.src.application.dto.project_member import (
    ProjectMemberAdd,
    ProjectMemberRead,
    ProjectMemberUpdate,
    ProjectOwnerUpdate,
)
from backend.src.domain.entities.project import (
    ProjectNotFoundError,
    ProjectOwnerChangeDeniedError,
    ProjectOwnerInactiveError,
    ProjectOwnerNotFoundError,
    ProjectOwnerOrganizationMismatchError,
    ProjectOwnerRequiredError,
)
from backend.src.domain.entities.project_member import (
    ProjectMemberConflictError,
    ProjectMemberDeniedError,
    ProjectMemberInactiveError,
    ProjectMemberNotFoundError,
    ProjectMemberOrganizationMismatchError,
    ProjectMemberUserNotFoundError,
)
from backend.src.domain.value_objects.permissions import Operation

router = APIRouter(
    prefix="/api/projects",
    tags=["project-members"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


def _not_found(detail: str = NOT_FOUND_DETAIL) -> HTTPException:
    """404 с общим телом: членства нет и оно другого проекта неразличимы."""
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


@router.get(
    "/{project_id}/members",
    response_model=list[ProjectMemberRead],
    summary="Список участников проекта",
)
async def list_project_members(
    project_id: UUID,
    service: ProjectMemberServiceDep,
    current_user: CurrentUserDep,
) -> list[ProjectMemberRead]:
    """Участники проекта: чтение по членству (или `ADMIN`).

    Наблюдатель видит список: `GET` — операция `READ`, доступная всем ролям
    внутри проекта.
    """
    try:
        members = await service.list_members(project_id, actor=current_user)
    except ProjectNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberDeniedError as err:
        raise _forbidden(str(err)) from err
    return [
        ProjectMemberRead.model_validate(member, from_attributes=True)
        for member in members
    ]


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberRead,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить участника по email",
)
@explicit_operation(Operation.MEMBERS)
async def add_project_member(
    project_id: UUID,
    payload: ProjectMemberAdd,
    service: ProjectMemberServiceDep,
    current_user: CurrentUserDep,
) -> ProjectMemberRead:
    """Добавить в проект существующего пользователя по email.

    Повторная выдача того же email идемпотентна: роль приводится к переданной,
    вторая строка не создаётся (`UNIQUE(project_id, user_id)` + `upsert`).
    Учётка **не** создаётся — за это отвечает `POST /api/users` (R2.7).
    """
    try:
        member = await service.add_member(
            project_id,
            email=payload.email,
            role_in_project=payload.role_in_project,
            actor=current_user,
        )
    except ProjectNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberDeniedError as err:
        raise _forbidden(str(err)) from err
    except (ProjectMemberUserNotFoundError, ProjectMemberNotFoundError) as err:
        raise _not_found("Пользователь не найден") from err
    except ProjectMemberInactiveError as err:
        raise _conflict(str(err)) from err
    except ProjectMemberOrganizationMismatchError as err:
        raise _conflict(str(err)) from err
    except ProjectMemberConflictError as err:
        raise _conflict(str(err)) from err
    return ProjectMemberRead.model_validate(member, from_attributes=True)


@router.patch(
    "/{project_id}/members/{member_id}",
    response_model=ProjectMemberRead,
    summary="Изменить роль участника проекта",
)
@explicit_operation(Operation.MEMBERS)
async def change_project_member_role(
    project_id: UUID,
    member_id: UUID,
    payload: ProjectMemberUpdate,
    service: ProjectMemberServiceDep,
    current_user: CurrentUserDep,
) -> ProjectMemberRead:
    """Сменить роль участника **этого** проекта.

    Членство адресуется парой «проект + участник»: `member_id` чужого проекта
    даёт 404, а не 403 — существование чужой строки не раскрывается.
    """
    try:
        member = await service.change_role(
            project_id,
            member_id,
            role_in_project=payload.role_in_project,
            actor=current_user,
        )
    except ProjectNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberDeniedError as err:
        raise _forbidden(str(err)) from err
    except ProjectMemberConflictError as err:
        raise _conflict(str(err)) from err
    return ProjectMemberRead.model_validate(member, from_attributes=True)


@router.delete(
    "/{project_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Снять участника с проекта",
)
@explicit_operation(Operation.MEMBERS)
async def remove_project_member(
    project_id: UUID,
    member_id: UUID,
    service: ProjectMemberServiceDep,
    current_user: CurrentUserDep,
) -> None:
    """Снять участника с проекта.

    Владельца и `gip` снять нельзя (409): проект остался бы без ГИПа, а
    `owner_user_id` ссылался бы на человека без членства — нарушение П-1.
    Передача проекта — `PATCH /api/projects/{project_id}/owner`.
    """
    try:
        await service.remove_member(project_id, member_id, actor=current_user)
    except ProjectNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberNotFoundError as err:
        raise _not_found() from err
    except ProjectMemberDeniedError as err:
        raise _forbidden(str(err)) from err
    except ProjectMemberConflictError as err:
        raise _conflict(str(err)) from err


@router.patch(
    "/{project_id}/owner",
    response_model=ProjectRead,
    summary="Передать владение проектом",
)
@explicit_operation(Operation.MEMBERS)
async def change_project_owner(
    project_id: UUID,
    payload: ProjectOwnerUpdate,
    service: ProjectServiceDep,
    current_user: CurrentUserDep,
) -> ProjectRead:
    """Передать владение: `ProjectService.change_owner` (уже проверяет актора).

    Право решает домен (`_ensure_can_change_owner`): `ADMIN`, текущий
    владелец, `gip` проекта; для безвладельного проекта — глобальная роль
    `GIP`/`ORG_HEAD`. Роут не дублирует правило, а переводит его отказы в
    HTTP: `ProjectOwnerChangeDeniedError` — 403, `ProjectOwnerNotFoundError` —
    404, `ProjectOwnerRequiredError`/`ProjectOwnerInactiveError` — 409.
    """
    try:
        project = await service.change_owner(
            project_id, payload.new_owner_id, actor=current_user
        )
    except ProjectNotFoundError as err:
        raise _not_found() from err
    except ProjectOwnerChangeDeniedError as err:
        raise _forbidden(str(err)) from err
    except ProjectOwnerNotFoundError as err:
        raise _not_found("Пользователь не найден") from err
    except (
        ProjectOwnerRequiredError,
        ProjectOwnerInactiveError,
        ProjectOwnerOrganizationMismatchError,
    ) as err:
        raise _conflict(str(err)) from err
    return ProjectRead.model_validate(project, from_attributes=True)
