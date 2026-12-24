"""Роуты для проектов.

POST /api/projects          — создать проект
GET  /api/projects          — список проектов
GET  /api/projects/{id}     — проект по ID
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    ProjectRepoDep,
    ProjectSectionRepoDep,
    ProjectServiceDep,
)
from backend.src.application.dto.project import (
    ProjectCreate,
    ProjectRead,
)
from backend.src.domain.entities.project import ProjectCodeAlreadyExistsError
from backend.src.domain.services.project_section_seed_service import (
    ensure_project_sections,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.src.domain.value_objects.section_presets import preset_for

router = APIRouter(
    prefix="/api/projects",
    tags=["projects"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


@router.post(
    "",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать проект",
)
async def create_project(
    payload: ProjectCreate,
    service: ProjectServiceDep,
    section_repo: ProjectSectionRepoDep,
    current_user: CurrentUserDep,
) -> ProjectRead:
    """Создать проект и заполнить его стартовым набором разделов (R1.5).

    Создание проекта целиком — в доменном сервисе (`ProjectService`), а не в
    роуте: там же пишется членство владельца `role_in_project='gip'` (правило
    П-1, «двойная запись владельца») в одной транзакции с проектом. Если
    членство не записалось, исключение откатит и проект — «проект без
    владельца-участника» не появится (после R3.1 такой проект был бы
    недоступен даже владельцу).

    Разделы создаются доменным сервисом (`ensure_project_sections`), роутер
    только передаёт проект и пресет по паре «стадия + тип объекта»: без
    разделов проект не может принять ни одну задачу — валидатор гранулярности
    требует код раздела проекта. Пресет — зеркало СОД (§8 Г1/Г2): состав
    выбирается как К0-b, а тип объекта у нового проекта ещё `None` (приходит
    из СОД pull'ом К0-a, §3.1.1), поэтому до первого pull действует пресет
    стадии по умолчанию. Сид идемпотентен и повторный вызов не затирает правки.

    Код проекта уникален (аудит 15.12.2026, MAJOR-4): он же адрес
    спайновских pull-маршрутов и ключ разрешения периметра в гварде, поэтому
    занятый код — доменный отказ `409`, а не вторая строка с тем же адресом.
    """
    try:
        saved = await service.create_project(
            name=payload.name,
            code=payload.code,
            stage=payload.stage,
            client=payload.client,
            contract_number=payload.contract_number,
            data_security_level=payload.data_security_level,
            owner_user_id=current_user.id,
            # G-B07: организация проекта — из актора, а не из тела запроса
            # (IDOR через organization_id закрыт). `NULL` у актора → `NULL`
            # у проекта: для остальных ролей такой проект закрыт (fail-closed),
            # создать его с чужой/выдуманной организацией нельзя.
            organization_id=current_user.organization_id,
        )
    except ProjectCodeAlreadyExistsError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err) or "проект с таким кодом уже есть",
        ) from err
    await ensure_project_sections(
        section_repo,
        saved.id,
        preset_for(saved.stage, saved.object_type),
    )
    return ProjectRead.model_validate(saved, from_attributes=True)


@router.get(
    "",
    response_model=list[ProjectRead],
    summary="Список проектов",
)
async def list_projects(
    repo: ProjectRepoDep,
    current_user: CurrentUserDep,
    limit: int = 100,
    offset: int = 0,
) -> list[ProjectRead]:
    """Проекты актора: администратор — все, ORG_HEAD — своей организации.

    Выборка — по **членству** (`repo.get_by_member`), а не по
    `projects.owner_user_id` (R2.3, решение D2): участник `group_lead`/
    `observer` своего проекта обязан видеть его в списке, а владелец видит
    проект потому, что двойная запись (П-1) дала ему членство `gip`. Проект
    без членства не видит никто, кроме администратора (fail-closed, П-3).
    G-B07: поверх членства — организация. `get_by_member` отдаёт только
    проекты организации пользователя (NULL-организация → пустой список);
    `ORG_HEAD` видит все проекты своей организации (`get_by_organization`,
    NULL → пустой список). `ADMIN` — глобальная роль владельца (без границы
    организации, см. `project_access`), поэтому получает `get_all`.
    """
    if current_user.is_administrator():
        projects = await repo.get_all(limit=limit, offset=offset)
    elif current_user.role == UserRole.ORG_HEAD:
        # NULL-организация → пустой список, а не «все компании» (G-B07).
        projects = (
            await repo.get_by_organization(
                current_user.organization_id, limit=limit, offset=offset
            )
            if current_user.organization_id is not None
            else []
        )
    else:
        projects = await repo.get_by_member(
            current_user.id, limit=limit, offset=offset
        )
    return [ProjectRead.model_validate(p, from_attributes=True) for p in projects]


@router.get(
    "/{project_id}",
    response_model=ProjectRead,
    summary="Проект по ID",
)
async def get_project(
    project_id: UUID,
    repo: ProjectRepoDep,
) -> ProjectRead:
    project = await repo.get_by_id(project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found",
        )
    return ProjectRead.model_validate(project, from_attributes=True)
