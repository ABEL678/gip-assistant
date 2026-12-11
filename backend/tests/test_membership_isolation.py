"""Изоляция доступа по членству: регресс-гейт R2.3 (без заглушки гварда).

Задача шага — перевести изоляцию с `projects.owner_user_id` на членство в
`project_members`, сохранив поведение для законных пользователей. Долг
`backend/tests/auth_test_utils.py` (156 тестов с подменённым
`enforce_ownership`) в этом шаге **не** закрывается, поэтому зелёный сьют сам
по себе прав не доказывает: в этом файле гвард **реальный**, подменены только
`get_current_user`, репозитории и внешние сервисы.

Проверяются три известных места аудита плюс хранилище:

* `access._project` (`enforce_ownership`) — путь `/api/projects/{id}`;
* `routes/projects.list_projects` — выборка по членству;
* `routes/spine._ensure_stage_access` — доступ по **телу** запроса
  (`POST /api/spine/pull/k3|k4|k5`, `release_stage_id` в JSON);
* `SqlAlchemyProjectRepository.get_by_member` — сам SQL на живой БД.

Матрица кейсов (требование шага): участник видит свой проект; не-участник
получает 404; владелец из `owner_user_id` видит проект, только если у него
есть членство; `ADMIN` видит всё и без членства.

Мутационная проверка шага (см. отчёт): если вернуть в политику чтение
`owner_user_id`, падают `test_non_member_gets_404_not_403`,
`test_owner_column_without_membership_is_404`,
`test_repository_ignores_owner_column_without_membership`.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    SpineContract,
    UserRole,
)

# ---------- фейки ----------


def _project(owner_id=None, *, name="P"):
    now = datetime.now(UTC)
    return Project(
        id=uuid4(),
        name=name,
        code="P",
        owner_user_id=owner_id,
        created_at=now,
        updated_at=now,
    )


def _membership(project_id, user_id, role=ProjectMemberRole.OBSERVER):
    return ProjectMember(
        project_id=project_id,
        user_id=user_id,
        role_in_project=role,
    )


async def _empty_session():
    yield None


def _app(router, user, *, membership=None, project=None):
    """Приложение с **реальным** `enforce_ownership` и фейковыми портами."""
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    return app


async def _request(app, method, path, body=None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


# ---------- `_project`: изоляция проекта по членству ----------


async def test_member_sees_project() -> None:
    """Участник видит свой проект (владелец в колонке — другой человек)."""
    member = User(id=uuid4(), name="Участник", role=UserRole.OBSERVER)
    project = _project(uuid4())
    app = _app(
        routes_ns.projects_router,
        member,
        project=project,
        membership=_membership(project.id, member.id),
    )

    response = await _request(app, "GET", f"/api/projects/{project.id}")

    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(project.id)


async def test_owner_column_with_membership_sees_project() -> None:
    """Владелец из `owner_user_id` видит проект — при наличии членства (П-1)."""
    owner = User(id=uuid4(), name="Владелец", role=UserRole.GIP)
    project = _project(owner.id)
    app = _app(
        routes_ns.projects_router,
        owner,
        project=project,
        membership=_membership(project.id, owner.id, ProjectMemberRole.GIP),
    )

    response = await _request(app, "GET", f"/api/projects/{project.id}")

    assert response.status_code == 200, response.text


async def test_owner_column_without_membership_is_404() -> None:
    """Регресс: колонка владельца без членства доступа не даёт (fail-closed)."""
    owner = User(id=uuid4(), name="Владелец", role=UserRole.GIP)
    project = _project(owner.id)
    app = _app(routes_ns.projects_router, owner, project=project)

    response = await _request(app, "GET", f"/api/projects/{project.id}")

    assert response.status_code == 404, response.text


async def test_non_member_gets_404_not_403() -> None:
    """Не-участник получает 404; тело совпадает с «проекта нет» (нет утечки)."""
    stranger = User(id=uuid4(), name="Чужой", role=UserRole.GIP)
    project = _project(uuid4())
    denied = await _request(
        _app(routes_ns.projects_router, stranger, project=project),
        "GET",
        f"/api/projects/{project.id}",
    )

    missing = await _request(
        _app(routes_ns.projects_router, stranger, project=None),
        "GET",
        f"/api/projects/{uuid4()}",
    )

    assert denied.status_code == 404, denied.text
    assert missing.status_code == 404, missing.text
    assert denied.json() == missing.json()


async def test_admin_sees_any_project_without_membership() -> None:
    """`ADMIN` видит чужой проект: исключение в политике, а не обход гварда."""
    admin = User(id=uuid4(), name="Админ", role=UserRole.ADMIN)
    project = _project(uuid4())
    app = _app(routes_ns.projects_router, admin, project=project)

    response = await _request(app, "GET", f"/api/projects/{project.id}")

    assert response.status_code == 200, response.text


# ---------- `list_projects`: выборка по членству ----------


async def test_list_projects_returns_member_projects() -> None:
    """Список проектов участника — по членству, а не по владению."""
    member = User(id=uuid4(), name="Участник", role=UserRole.GROUP_LEAD)
    own = _project(uuid4(), name="Свой")
    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_member.return_value = [own]
    app.dependency_overrides[deps.get_project_repo] = lambda: repo

    response = await _request(app, "GET", "/api/projects")

    assert response.status_code == 200, response.text
    assert [p["name"] for p in response.json()] == ["Свой"]
    assert repo.get_by_member.await_args.args[0] == member.id
    repo.get_by_owner.assert_not_awaited()


async def test_list_projects_admin_uses_get_all() -> None:
    """`ADMIN` получает все проекты (`get_all`), без выборки по членству."""
    admin = User(id=uuid4(), name="Админ", role=UserRole.ADMIN)
    app = _app(routes_ns.projects_router, admin)
    repo = AsyncMock()
    repo.get_all.return_value = [_project(name="A"), _project(name="B")]
    app.dependency_overrides[deps.get_project_repo] = lambda: repo

    response = await _request(app, "GET", "/api/projects")

    assert response.status_code == 200, response.text
    assert len(response.json()) == 2
    repo.get_all.assert_awaited_once()


# ---------- `_ensure_stage_access`: доступ по телу запроса ----------


def _pull_result():
    """Доменный результат pull, достаточный для `_pull_result`."""
    return SimpleNamespace(
        status="ok",
        contract=SpineContract.K3,
        accepted=0,
        duplicates=0,
        diagnostics=[],
        payload_version="v1",
        fetched_at=datetime.now(UTC),
    )


def _pull_app(user, *, project, membership=None):
    """Приложение для `POST /api/spine/pull/k3` (этап — в теле запроса)."""
    app = _app(
        routes_ns.spine_router,
        user,
        project=project,
        membership=membership,
    )
    stage = SimpleNamespace(id=uuid4(), project_id=project.id if project else uuid4())
    app.dependency_overrides[deps.get_release_stage_repo] = lambda: AsyncMock(
        get=AsyncMock(return_value=stage)
    )
    app.dependency_overrides[deps.get_spine_sync_service] = lambda: AsyncMock(
        pull_k3=AsyncMock(return_value=_pull_result()),
        pull_k4=AsyncMock(return_value=_pull_result()),
        pull_k5=AsyncMock(return_value=_pull_result()),
    )
    return app, stage


async def test_pull_k3_denies_non_member_by_body_stage() -> None:
    """Не-участник: этап из тела запроса даёт 404, а не 403 (fail-closed)."""
    stranger = User(id=uuid4(), name="Чужой", role=UserRole.GIP)
    project = _project(uuid4())
    app, stage = _pull_app(stranger, project=project)

    response = await _request(
        app, "POST", "/api/spine/pull/k3", {"release_stage_id": str(stage.id)}
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def test_pull_k3_allows_member_of_stage_project() -> None:
    """Участник проекта этапа проходит проверку по телу запроса (200)."""
    member = User(id=uuid4(), name="Участник", role=UserRole.GIP)
    project = _project(uuid4())
    app, stage = _pull_app(
        member,
        project=project,
        membership=_membership(project.id, member.id),
    )

    response = await _request(
        app, "POST", "/api/spine/pull/k3", {"release_stage_id": str(stage.id)}
    )

    assert response.status_code == 200, response.text


async def test_pull_k3_allows_admin() -> None:
    """`ADMIN` проходит проверку доступа к этапу без членства."""
    admin = User(id=uuid4(), name="Админ", role=UserRole.ADMIN)
    project = _project(uuid4())
    app, stage = _pull_app(admin, project=project)

    response = await _request(
        app, "POST", "/api/spine/pull/k3", {"release_stage_id": str(stage.id)}
    )

    assert response.status_code == 200, response.text


# ---------- хранилище: `get_by_member` ----------


@pytest.fixture
async def membership_rows():
    """Владелец-колонка без членства + проект с членством; уборка в teardown."""
    async with AsyncSessionLocal() as session:
        user = UserModel(
            name="Пользователь R2.3",
            email=f"r23-isolation-{uuid4()}@example.com",
            role="GIP",
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        owned = ProjectModel(
            name="Владелец без членства",
            code=f"R23-OWNER-{uuid4()}",
            owner_user_id=user_id,
        )
        member_of = ProjectModel(
            name="Проект с членством",
            code=f"R23-MEMBER-{uuid4()}",
        )
        session.add_all([owned, member_of])
        await session.flush()
        session.add(
            ProjectMemberModel(
                project_id=member_of.id,
                user_id=user_id,
                role_in_project="observer",
            )
        )
        owned_id, member_of_id = owned.id, member_of.id
        await session.commit()

    yield user_id, owned_id, member_of_id

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id.in_([owned_id, member_of_id])
            )
        )
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.user_id == user_id
            )
        )
        await session.execute(
            delete(ProjectModel).where(
                ProjectModel.id.in_([owned_id, member_of_id])
            )
        )
        await session.execute(delete(UserModel).where(UserModel.id == user_id))
        await session.commit()


async def test_repository_ignores_owner_column_without_membership(
    membership_rows,
) -> None:
    """`get_by_member` отдаёт проект по членству и **не** отдаёт проект-владение.

    Это проверка самого SQL: если выборка вернётся к
    `where(owner_user_id == user_id)`, тест получит «владельца без членства»
    и упадёт — ровно та регрессия, ради которой шаг делается.
    """
    user_id, owned_id, member_of_id = membership_rows
    async with AsyncSessionLocal() as session:
        projects = await SqlAlchemyProjectRepository(session).get_by_member(
            user_id
        )
    ids = {p.id for p in projects}
    assert member_of_id in ids
    assert owned_id not in ids
