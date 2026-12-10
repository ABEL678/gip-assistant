"""Сквозной тест: `bootstrap_admin` не расщепляет администратора (BLOCKER B-1).

Пакет R1.1 перевёл `require_admin` (админские LLM-роуты) на роль `ADMIN`, но
проверки прав в `adapters/api/access.py` (`_project`, `require_admin_on_write`),
`domain/services/project_access.py:13` и роутах `projects`/`spine` по-прежнему
решают по флагу `users.is_admin`. Поэтому скрипт бутстрапа выставляет **оба**
носителя — роль и флаг (deprecated-совместимость до R2.x).

Тест важен тем, что проверяет не атрибут доменной сущности, а **поведение
проверок, которые читают флаг**: если шим из `bootstrap_admin.py` убрать,
администратор с чистой установки снова получит 403 на чужой проект и на
запись глобального справочника — и этот файл упадёт. Негативный контроль
(`test_non_admin_before_bootstrap_is_rejected`) доказывает, что проверки
действительно всё ещё читают флаг, то есть позитивные тесты не проходят
безосновательно.

Отличие от `test_bootstrap_admin.py`: там `AsyncMock`-репозитории, здесь
живая БД `gip_assistant` (данные тестовые, как в `test_project_members.py`):
строки создаются с уникальным uuid и удаляются в teardown.
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import delete

from backend.scripts.bootstrap_admin import bootstrap_admin
from backend.src.adapters.api.access import _project, require_admin_on_write
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories import (
    SqlAlchemyProjectMemberRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole


@dataclass(frozen=True)
class BootstrapWorld:
    """Данные теста: кандидат в админы, чужой проект и его владелец."""

    admin_email: str
    owner_email: str
    admin_id: UUID
    owner_id: UUID
    project_id: UUID


def _post_request(path: str = "/api/document-types") -> Request:
    """POST-запрос без тела: `require_admin_on_write` смотрит только метод."""
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "path": path,
            "headers": [],
            "query_string": b"",
        }
    )


@pytest.fixture
async def world() -> BootstrapWorld:
    """Пользователь-кандидат, чужой проект и его владелец; уборка в teardown."""
    stamp = uuid4().hex[:12]
    admin_email = f"b1-admin-{stamp}@example.com"
    owner_email = f"b1-owner-{stamp}@example.com"

    async with AsyncSessionLocal() as session:
        owner = UserModel(name="Владелец чужого проекта", email=owner_email, role="OBSERVER")
        admin = UserModel(name="Кандидат в администраторы", email=admin_email, role="OBSERVER")
        session.add_all([owner, admin])
        await session.flush()
        project = ProjectModel(name="Чужой проект B-1", code=f"B1-{stamp}", owner_user_id=owner.id)
        session.add(project)
        await session.flush()
        # Правило П-1 (гейт «двойная запись владельца»): проект с владельцем
        # обязан иметь членство `gip` этого же пользователя — иначе этот
        # тестовый проект нарушал бы инвариант, который проверяет
        # `test_project_members.py::test_owner_membership_invariant_holds`.
        session.add(
            ProjectMemberModel(
                project_id=project.id,
                user_id=owner.id,
                role_in_project="gip",
            )
        )
        await session.flush()
        ctx = BootstrapWorld(
            admin_email=admin_email,
            owner_email=owner_email,
            admin_id=admin.id,
            owner_id=owner.id,
            project_id=project.id,
        )
        await session.commit()

    yield ctx

    async with AsyncSessionLocal() as session:
        await session.execute(delete(ProjectModel).where(ProjectModel.id == ctx.project_id))
        await session.execute(
            delete(UserModel).where(UserModel.id.in_([ctx.admin_id, ctx.owner_id]))
        )
        await session.commit()


async def _run_bootstrap(email: str, *, role_gip: bool = False):
    """Запустить скрипт бутстрапа на живой БД так же, как это делает CLI."""
    async with AsyncSessionLocal() as session:
        result = await bootstrap_admin(
            SqlAlchemyUserRepository(session),
            SqlAlchemyProjectRepository(session),
            email,
            member_repo=SqlAlchemyProjectMemberRepository(session),
            role_gip=role_gip,
        )
        await session.commit()
    return result


async def _reload(email: str) -> User:
    """Перечитать пользователя из БД (в обход in-memory состояния скрипта)."""
    async with AsyncSessionLocal() as session:
        user = await SqlAlchemyUserRepository(session).get_by_email(email)
    assert user is not None, f"пользователь {email} не найден после bootstrap"
    return user


async def test_bootstrap_persists_role_and_flag(world: BootstrapWorld) -> None:
    """После скрипта в БД и роль `ADMIN`, и флаг `is_admin = true`."""
    result = await _run_bootstrap(world.admin_email)

    assert result.role == UserRole.ADMIN.value
    user = await _reload(world.admin_email)
    assert user.role == UserRole.ADMIN
    assert user.is_admin is True


async def test_bootstrap_is_idempotent_on_live_db(world: BootstrapWorld) -> None:
    """Повторный запуск не меняет состояние и не снимает флаг."""
    await _run_bootstrap(world.admin_email)
    again = await _run_bootstrap(world.admin_email)

    assert again.promoted is False
    user = await _reload(world.admin_email)
    assert user.role == UserRole.ADMIN
    assert user.is_admin is True


async def test_admin_from_bootstrap_passes_require_admin_on_write(
    world: BootstrapWorld,
) -> None:
    """Запись глобального справочника не 403: `require_admin_on_write` читает флаг."""
    await _run_bootstrap(world.admin_email)
    admin = await _reload(world.admin_email)

    # Не должно бросить HTTPException: до шима здесь был 403 «Требуется администратор».
    await require_admin_on_write(_post_request(), admin)


async def test_admin_from_bootstrap_sees_foreign_project(world: BootstrapWorld) -> None:
    """Доступ к чужому проекту не 403: `access._project` читает флаг."""
    await _run_bootstrap(world.admin_email)
    admin = await _reload(world.admin_email)

    async with AsyncSessionLocal() as session:
        project = await _project(world.project_id, admin, SqlAlchemyProjectRepository(session))

    assert project.id == world.project_id


async def test_non_admin_before_bootstrap_is_rejected(world: BootstrapWorld) -> None:
    """Негативный контроль: проверки по-прежнему читают флаг, а не роль.

    Тот же пользователь **до** bootstrap (`role=OBSERVER`, `is_admin=false`)
    получает 403 и на запись справочника, и на чужой проект. Значит,
    позитивные тесты выше проходят именно за счёт флага, выставленного
    скриптом, — то есть стерегут возврат расщепления.
    """
    not_admin = await _reload(world.admin_email)
    assert not_admin.role == UserRole.OBSERVER
    assert not_admin.is_admin is False

    with pytest.raises(HTTPException) as write_error:
        await require_admin_on_write(_post_request(), not_admin)
    assert write_error.value.status_code == 403

    async with AsyncSessionLocal() as session:
        with pytest.raises(HTTPException) as project_error:
            await _project(world.project_id, not_admin, SqlAlchemyProjectRepository(session))
    assert project_error.value.status_code == 403


async def test_role_gip_does_not_grant_admin_flag(world: BootstrapWorld) -> None:
    """`--role GIP` не выдаёт админских прав: роль `GIP`, флаг `false`."""
    result = await _run_bootstrap(world.admin_email, role_gip=True)

    assert result.role == UserRole.GIP.value
    user = await _reload(world.admin_email)
    assert user.role == UserRole.GIP
    assert user.is_admin is False
