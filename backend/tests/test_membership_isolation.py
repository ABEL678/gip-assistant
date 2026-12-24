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
from backend.src.adapters.db.models.organization import (
    Organization as OrganizationModel,
)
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
    ManagementDecisionStatus,
    ProjectMemberRole,
    SpineContract,
    UserRole,
)

# ---------- фейки ----------

#: Организация акторов и проектов этих кейсов (G-B07: NULL организация →
#: отказ, поэтому положительные кейсы обязаны быть в одной организации).
ORG = uuid4()


def _project(owner_id=None, *, name="P"):
    now = datetime.now(UTC)
    return Project(
        id=uuid4(),
        name=name,
        code="P",
        owner_user_id=owner_id,
        organization_id=ORG,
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
        get_by_id=AsyncMock(return_value=project),
        get_by_code=AsyncMock(return_value=project),
        get_id_by_code=AsyncMock(return_value=project.id if project else None),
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
    member = User(
        id=uuid4(), name="Участник", role=UserRole.OBSERVER, organization_id=ORG
    )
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
    owner = User(
        id=uuid4(), name="Владелец", role=UserRole.GIP, organization_id=ORG
    )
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
    owner = User(
        id=uuid4(), name="Владелец", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(owner.id)
    app = _app(routes_ns.projects_router, owner, project=project)

    response = await _request(app, "GET", f"/api/projects/{project.id}")

    assert response.status_code == 404, response.text


async def test_non_member_gets_404_not_403() -> None:
    """Не-участник получает 404; тело совпадает с «проекта нет» (нет утечки)."""
    stranger = User(
        id=uuid4(), name="Чужой", role=UserRole.GIP, organization_id=ORG
    )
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
    stranger = User(
        id=uuid4(), name="Чужой", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    app, stage = _pull_app(stranger, project=project)

    response = await _request(
        app,
        "POST",
        f"/api/spine/projects/{project.code}/pull/k3",
        {"release_stage_id": str(stage.id)},
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def test_pull_k3_allows_member_of_stage_project() -> None:
    """Участник проекта этапа проходит проверку по телу запроса (200)."""
    member = User(
        id=uuid4(), name="Участник", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    app, stage = _pull_app(
        member,
        project=project,
        membership=_membership(project.id, member.id),
    )

    response = await _request(
        app,
        "POST",
        f"/api/spine/projects/{project.code}/pull/k3",
        {"release_stage_id": str(stage.id)},
    )

    assert response.status_code == 200, response.text


async def test_pull_k3_allows_admin() -> None:
    """`ADMIN` проходит проверку доступа к этапу без членства."""
    admin = User(id=uuid4(), name="Админ", role=UserRole.ADMIN)
    project = _project(uuid4())
    app, stage = _pull_app(admin, project=project)

    response = await _request(
        app,
        "POST",
        f"/api/spine/projects/{project.code}/pull/k3",
        {"release_stage_id": str(stage.id)},
    )

    assert response.status_code == 200, response.text


# ---------- ветки stage_id и decision_id — с ЖИВЫМ гвардом (F-3) ----------
#
# `backend/tests/test_spine_routes.py` глушит гвард заглушкой в
# `.dependency_overrides` для `enforce_ownership`, и
# ветки гварда по `stage_id` (`access.py` — `stage_id` → этап → проект) и по
# `decision_id` (`management_repo`) не проверялись нигде (аудит F-3). Здесь те
# же маршруты собираются с **реальным** гвардом: подменены только
# `get_current_user` и порты, поэтому отказ приходит из доменной политики
# `project_access.ensure_access`.


class _DecisionStub:
    """Сервис решения: отдаёт и утверждает объект с `project_id` проекта."""

    def __init__(self, project_id) -> None:
        now = datetime.now(UTC)
        self.decision = SimpleNamespace(
            id=uuid4(),
            project_id=project_id,
            release_stage_id=uuid4(),
            formulation="Решение по составу работ этапа",
            rationale=None,
            basis="rule",
            basis_ref=None,
            status=ManagementDecisionStatus.PROPOSED,
            approved_by=None,
            approved_at=None,
            sent_at=None,
            implemented_at=None,
            verified_at=None,
            created_at=now,
            updated_at=now,
        )

    async def get(self, decision_id):
        return self.decision

    async def approve(self, decision_id, user):
        self.decision.status = ManagementDecisionStatus.APPROVED
        return self.decision


class _SyncStub:
    """Заглушка синхронизации: К1/К2 не запрашиваются в этих кейсах."""

    async def push_backlog_items(self, stage_id, **kwargs):  # pragma: no cover
        raise AssertionError("guard обязан отклонить запрос до сервиса")

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        raise AssertionError("guard обязан отклонить запрос до сервиса")  # pragma: no cover


def _spine_app(user, *, project, membership=None, stage=None, decision=None):
    """Приложение спайна с живым гвардом и фейковыми портами."""
    app = _app(
        routes_ns.spine_router,
        user,
        project=project,
        membership=membership,
    )
    app.dependency_overrides[deps.get_release_stage_repo] = lambda: AsyncMock(
        get=AsyncMock(return_value=stage)
    )
    app.dependency_overrides[deps.get_management_decision_repo] = lambda: (
        AsyncMock(get=AsyncMock(return_value=decision))
    )
    app.dependency_overrides[deps.get_spine_sync_service] = lambda: _SyncStub()
    if decision is not None:
        app.dependency_overrides[deps.get_management_decision_service] = (
            lambda: _DecisionStub(decision.project_id)
        )
    return app


async def test_sync_stage_denies_non_member_by_stage_id() -> None:
    """`POST /release-stages/{stage_id}/sync`: чужой этап → 404 из гварда.

    Маршрут глушится заглушкой в `test_spine_routes.py`; здесь гвард реальный,
    поэтому проверяется именно ветка `stage_id` (`access.enforce_ownership`:
    этап → проект → членство) и тело отказа, неотличимое от «этапа нет».
    """
    stranger = User(
        id=uuid4(), name="Чужой", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    stage = SimpleNamespace(id=uuid4(), project_id=project.id)
    app = _spine_app(stranger, project=project, stage=stage)

    response = await _request(
        app, "POST", f"/api/release-stages/{stage.id}/sync", {"contracts": []}
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def test_sync_stage_allows_member_of_stage_project() -> None:
    """Положительный контроль: участник проекта этапа проходит гвард (200)."""
    member = User(
        id=uuid4(), name="Участник", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    stage = SimpleNamespace(id=uuid4(), project_id=project.id)
    app = _spine_app(
        member,
        project=project,
        membership=_membership(project.id, member.id),
        stage=stage,
    )

    response = await _request(
        app, "POST", f"/api/release-stages/{stage.id}/sync", {"contracts": []}
    )

    assert response.status_code == 200, response.text


async def test_approve_decision_denies_non_member_by_decision_id() -> None:
    """`POST /management-decisions/{decision_id}/approve`: чужое решение → 404.

    Ветка гварда `decision_id` для `/api/management-decisions` читает
    `management_repo`; до этого теста она проверялась только под заглушкой
    `enforce_ownership` (аудит F-3).
    """
    stranger = User(
        id=uuid4(), name="Чужой", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    decision = SimpleNamespace(id=uuid4(), project_id=project.id)
    app = _spine_app(stranger, project=project, decision=decision)

    response = await _request(
        app, "POST", f"/api/management-decisions/{decision.id}/approve"
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def test_approve_decision_allows_member_of_decision_project() -> None:
    """Положительный контроль: участник проекта решения проходит гвард (200)."""
    member = User(
        id=uuid4(), name="Участник", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(uuid4())
    decision = SimpleNamespace(id=uuid4(), project_id=project.id)
    app = _spine_app(
        member,
        project=project,
        membership=_membership(project.id, member.id),
        decision=decision,
    )

    response = await _request(
        app, "POST", f"/api/management-decisions/{decision.id}/approve"
    )

    assert response.status_code == 200, response.text


# ---------- хранилище: `get_by_member` ----------


@pytest.fixture
async def membership_rows():
    """Владелец-колонка без членства + проект с членством; уборка в teardown.

    G-B07: пользователь и проекты — в одной организации (иначе выборка пуста
    по fail-closed и тест перестаёт проверять именно членство).
    """
    async with AsyncSessionLocal() as session:
        org = OrganizationModel(name=f"R2.3 org {uuid4()}")
        session.add(org)
        await session.flush()
        org_id = org.id
        user = UserModel(
            name="Пользователь R2.3",
            email=f"r23-isolation-{uuid4()}@example.com",
            role="GIP",
            organization_id=org_id,
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        owned = ProjectModel(
            name="Владелец без членства",
            code=f"R23-OWNER-{uuid4()}",
            owner_user_id=user_id,
            organization_id=org_id,
        )
        member_of = ProjectModel(
            name="Проект с членством",
            code=f"R23-MEMBER-{uuid4()}",
            organization_id=org_id,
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

    yield user_id, owned_id, member_of_id, org_id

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
        await session.execute(
            delete(OrganizationModel).where(OrganizationModel.id == org_id)
        )
        await session.commit()


async def test_repository_ignores_owner_column_without_membership(
    membership_rows,
) -> None:
    """`get_by_member` отдаёт проект по членству и **не** отдаёт проект-владение.

    Это проверка самого SQL: если выборка вернётся к
    `where(owner_user_id == user_id)`, тест получит «владельца без членства»
    и упадёт — ровно та регрессия, ради которой шаг делается.
    """
    user_id, owned_id, member_of_id, _org_id = membership_rows
    async with AsyncSessionLocal() as session:
        projects = await SqlAlchemyProjectRepository(session).get_by_member(
            user_id
        )
    ids = {p.id for p in projects}
    assert member_of_id in ids
    assert owned_id not in ids
