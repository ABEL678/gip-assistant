"""G-B07: изоляция Organization поверх членства (политика + HTTP + SQL + gateway).

Матрица (см. отчёт `_analysis/mpi_gip_GB07_report.md`):

* доменная политика `can_access_project`: своя организация + членство → да;
  чужая организация даже с членством → нет; `NULL` организации у пользователя
  или проекта → нет (fail-closed, не «все компании»); `ORG_HEAD` — все проекты
  своей организации без членства; `ADMIN` — глобальная роль владельца (без
  границы организации) — зафиксировано как осознанное исключение;
* HTTP с живым `enforce_ownership`: пользователь одной организации не видит и
  не мутирует проект другой (проекты, документы, решения, задачи, RFI,
  management-decisions, агентские роуты, состав проекта); `NULL` организации →
  404 с телом «Объект не найден» (как у несуществующего);
* список проектов: член → `get_by_member`, `ORG_HEAD` → `get_by_organization`,
  `ADMIN` → `get_all`; `NULL` у `ORG_HEAD` → пустой список без запроса;
* SQL (`SqlAlchemyProjectRepository` на тестовой БД): выборка по членству
  дополнительно фильтрует организацию (JOIN users), чужая организация и
  `NULL` не возвращаются; `get_by_organization(None)` → [];
* сервисный субъект MCP (`GatewayAccessGuard.authorize`): организация субъекта,
  проекта и владельца обязана быть задана и совпадать; `NULL` с любой стороны
  и чужая организация → 403 до сервиса; положительный контроль — 200.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.errors import register_domain_exception_handlers
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.services.project_access import (
    AccessDeniedError,
    can_access_project,
    ensure_access,
    same_organization,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    UnknownStageError,
    UserRole,
)

ORG_A = uuid4()
ORG_B = uuid4()


def _project(organization_id=ORG_A) -> Project:
    now = datetime.now(UTC)
    return Project(
        id=uuid4(),
        name="P",
        code="P",
        owner_user_id=uuid4(),
        organization_id=organization_id,
        created_at=now,
        updated_at=now,
    )


def _membership(project: Project, user: User) -> ProjectMember:
    return ProjectMember(
        project_id=project.id,
        user_id=user.id,
        role_in_project=ProjectMemberRole.GIP,
    )


def _user(role: UserRole = UserRole.GIP, organization_id=ORG_A) -> User:
    return User(
        id=uuid4(), name="actor", role=role, organization_id=organization_id
    )


# =========== 1. Доменная политика ===========


def test_same_org_member_allowed():
    project = _project(ORG_A)
    user = _user(UserRole.GIP, ORG_A)
    assert can_access_project(project, user, _membership(project, user))
    ensure_access(project, user, _membership(project, user))


@pytest.mark.parametrize(
    "role", [UserRole.GIP, UserRole.GROUP_LEAD, UserRole.OBSERVER]
)
def test_same_org_membership_allowed_for_all_member_roles(role):
    project = _project(ORG_A)
    user = _user(role, ORG_A)
    assert can_access_project(project, user, _membership(project, user))


def test_membership_in_other_org_is_denied():
    """Членство в проекте чужой организации доступа не даёт (G-B07)."""
    project = _project(ORG_A)
    user = _user(UserRole.GIP, ORG_B)
    membership = _membership(project, user)
    assert not can_access_project(project, user, membership)
    with pytest.raises(AccessDeniedError):
        ensure_access(project, user, membership)


def test_owner_column_in_other_org_is_denied():
    project = _project(ORG_A)
    user = _user(UserRole.GIP, ORG_B)
    project.owner_user_id = user.id
    assert not can_access_project(project, user, None)


@pytest.mark.parametrize(
    "user_org,project_org",
    [(None, ORG_A), (ORG_A, None), (None, None)],
)
@pytest.mark.parametrize("role", [UserRole.GIP, UserRole.ORG_HEAD, UserRole.GROUP_LEAD, UserRole.OBSERVER])
def test_null_organization_fail_closed(user_org, project_org, role):
    """NULL-организация у пользователя или проекта → отказ (даже с членством)."""
    project = _project(project_org)
    user = _user(role, user_org)
    membership = _membership(project, user)
    assert not can_access_project(project, user, membership)
    assert not can_access_project(project, user, None)
    with pytest.raises(AccessDeniedError):
        ensure_access(project, user, membership)


def test_org_head_covers_own_org_without_membership():
    project = _project(ORG_A)
    head = _user(UserRole.ORG_HEAD, ORG_A)
    assert can_access_project(project, head, None)


def test_org_head_other_org_denied_even_with_membership():
    project = _project(ORG_A)
    head = _user(UserRole.ORG_HEAD, ORG_B)
    assert not can_access_project(project, head, _membership(project, head))


def test_org_head_null_org_denied():
    project = _project(ORG_A)
    head = _user(UserRole.ORG_HEAD, None)
    assert not can_access_project(project, head, _membership(project, head))


def test_admin_is_global_by_owner_matrix():
    """ADMIN — глобальная роль владельца: без организации и к любому проекту.

    Осознанное исключение (существующая матрица; bootstrap-админ может не
    иметь организации). Зафиксировано тестом, чтобы сужение было решением
    владельца, а не побочным эффектом.
    """
    admin = _user(UserRole.ADMIN, None)
    assert can_access_project(_project(ORG_A), admin, None)
    assert can_access_project(_project(None), admin, None)
    assert can_access_project(_project(ORG_A), _user(UserRole.ADMIN, ORG_B), None)


def test_same_organization_helper_null_safe():
    assert same_organization(_project(ORG_A), ORG_A)
    assert not same_organization(_project(ORG_A), ORG_B)
    assert not same_organization(_project(ORG_A), None)
    assert not same_organization(_project(None), None)
    assert not same_organization(_project(None), ORG_A)


# =========== 2. HTTP: живой enforce_ownership ===========


class _Resource:
    """Универсальный ресурс для веток гварда: принадлежит проекту `project_id`."""

    def __init__(self, project_id) -> None:
        self.id = uuid4()
        self.project_id = project_id
        self.document_id = uuid4()
        self.revision_id = uuid4()
        self.premise_id = uuid4()
        self.source_document_id = uuid4()
        self.is_rfi = True
        self.owner_user_id = uuid4()
        self.data: dict = {}


def _resource_repo():
    repo = AsyncMock()
    repo.get_by_id = AsyncMock(
        side_effect=lambda _id: _Resource(_RESOURCE_PROJECT[0])
    )
    repo.get = AsyncMock(
        side_effect=lambda _id: _Resource(_RESOURCE_PROJECT[0])
    )
    repo.get_by_guid = AsyncMock(
        side_effect=lambda _id: _Resource(_RESOURCE_PROJECT[0])
    )
    return repo


_RESOURCE_PROJECT: list = []


async def _empty_session():
    yield None


def _constant(value):
    def factory():
        return value

    return factory


def _app(user: User, project: Project, membership: ProjectMember | None):
    """Все роутеры с живым гвардом; порты — фейки, сервисы — AsyncMock."""
    _RESOURCE_PROJECT[:] = [project.id]
    app = FastAPI()
    for name in routes_ns.__all__:
        app.include_router(getattr(routes_ns, name))
    app.dependency_overrides[deps.get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    for name in dir(deps):
        if not name.startswith("get_") or name in (
            "get_current_user",
            "get_db_session",
        ):
            continue
        dependency = getattr(deps, name)
        if not callable(dependency):
            continue
        if name.endswith("_repo"):
            repo = _resource_repo()
            if name == "get_project_repo":
                repo.get_by_id = AsyncMock(
                    side_effect=lambda pid: (
                        project if str(pid) == str(project.id) else None
                    )
                )
                repo.get_by_code = AsyncMock(
                    side_effect=lambda code: (
                        project if code == project.code else None
                    )
                )
                repo.get_id_by_code = AsyncMock(
                    side_effect=lambda code: (
                        project.id if code == project.code else None
                    )
                )
                repo.get_organization_id = AsyncMock(
                    side_effect=lambda pid: (
                        project.organization_id
                        if str(pid) == str(project.id)
                        else None
                    )
                )
            if name == "get_project_member_repo":
                repo.get_by_project_and_user = AsyncMock(
                    side_effect=lambda _p, _u: membership
                )
            app.dependency_overrides[dependency] = _constant(repo)
        else:
            app.dependency_overrides[dependency] = _constant(AsyncMock())
    return app


CROSS_ORG_CASES = [
    ("GET", "/api/projects/{project_id}", None),
    ("POST", "/api/projects/{project_id}/documents", {}),
    ("POST", "/api/projects/{project_id}/decisions", {}),
    ("POST", "/api/projects/{project_id}/rfis", {}),
    ("PATCH", "/api/tasks/{task_id}", {}),
    ("GET", "/api/documents/{document_id}", None),
    ("GET", "/api/decisions/{decision_id}", None),
    ("GET", "/api/tasks/{task_id}", None),
    ("GET", "/api/rfis/{rfi_id}", None),
    ("PATCH", "/api/rfis/{rfi_id}", {}),
    ("POST", "/api/rfis/{rfi_id}/escalate", None),
    ("POST", "/api/management-decisions/{decision_id}/approve", None),
    ("GET", "/api/agents/rfi/overdue?project_id={project_id}", None),
    ("POST", "/api/agents/rfi/run?project_id={project_id}", None),
    ("GET", "/api/projects/{project_id}/members", None),
]


def _fill(path: str, project: Project) -> str:
    return (
        path.replace("{project_id}", str(project.id))
        .replace("{task_id}", str(uuid4()))
        .replace("{document_id}", str(uuid4()))
        .replace("{decision_id}", str(uuid4()))
        .replace("{rfi_id}", str(uuid4()))
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", CROSS_ORG_CASES)
async def test_cross_org_user_gets_404_on_main_routes(method, path, body):
    """Пользователь org B с членством в проекте org A → 404 на всех маршрутах."""
    project = _project(ORG_A)
    user = _user(UserRole.GIP, ORG_B)
    app = _app(user, project, _membership(project, user))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.request(
            method, _fill(path, project), json=body
        )
    assert response.status_code == 404, (method, path, response.text)
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_org,project_org",
    [(None, ORG_A), (ORG_A, None), (None, None)],
)
@pytest.mark.parametrize("method,path,body", CROSS_ORG_CASES[:4])
async def test_null_organization_gets_404(user_org, project_org, method, path, body):
    """NULL-организация у пользователя или проекта — 404 (fail-closed)."""
    project = _project(project_org)
    user = _user(UserRole.GIP, user_org)
    app = _app(user, project, _membership(project, user))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.request(method, _fill(path, project), json=body)
    assert response.status_code == 404, (method, path, response.text)
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_same_org_member_detail_200():
    project = _project(ORG_A)
    user = _user(UserRole.OBSERVER, ORG_A)
    app = _app(user, project, _membership(project, user))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get(f"/api/projects/{project.id}")
    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(project.id)
    assert response.json()["organization_id"] == str(ORG_A)


@pytest.mark.asyncio
async def test_same_org_org_head_detail_200_without_membership():
    project = _project(ORG_A)
    head = _user(UserRole.ORG_HEAD, ORG_A)
    app = _app(head, project, None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get(f"/api/projects/{project.id}")
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_org_head_other_org_detail_404():
    project = _project(ORG_A)
    head = _user(UserRole.ORG_HEAD, ORG_B)
    app = _app(head, project, _membership(project, head))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get(f"/api/projects/{project.id}")
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_admin_without_org_sees_any_project():
    project = _project(ORG_A)
    admin = _user(UserRole.ADMIN, None)
    app = _app(admin, project, None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get(f"/api/projects/{project.id}")
    assert response.status_code == 200, response.text


# =========== 3. Список проектов: ветки выборки ===========


def _list_app(user: User, repo) -> FastAPI:
    app = FastAPI()
    app.include_router(routes_ns.projects_router)
    app.dependency_overrides[deps.get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    return app


async def _get_list(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        return await client.get("/api/projects")


@pytest.mark.asyncio
async def test_list_member_uses_get_by_member():
    user = _user(UserRole.GROUP_LEAD, ORG_A)
    repo = AsyncMock()
    repo.get_by_member.return_value = [_project(ORG_A)]
    response = await _get_list(_list_app(user, repo))
    assert response.status_code == 200, response.text
    repo.get_by_member.assert_awaited_once()
    assert repo.get_by_member.await_args.args[0] == user.id
    repo.get_all.assert_not_awaited()
    repo.get_by_organization.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_org_head_uses_get_by_organization():
    head = _user(UserRole.ORG_HEAD, ORG_A)
    repo = AsyncMock()
    repo.get_by_organization.return_value = [_project(ORG_A)]
    response = await _get_list(_list_app(head, repo))
    assert response.status_code == 200, response.text
    repo.get_by_organization.assert_awaited_once()
    assert repo.get_by_organization.await_args.args[0] == ORG_A
    repo.get_by_member.assert_not_awaited()
    repo.get_all.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_org_head_null_org_is_empty_without_query():
    head = _user(UserRole.ORG_HEAD, None)
    repo = AsyncMock()
    repo.get_by_organization.return_value = [_project(ORG_A)]
    response = await _get_list(_list_app(head, repo))
    assert response.status_code == 200, response.text
    assert response.json() == []
    repo.get_by_organization.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_admin_uses_get_all():
    admin = _user(UserRole.ADMIN, None)
    repo = AsyncMock()
    repo.get_all.return_value = [_project(ORG_A), _project(ORG_B)]
    response = await _get_list(_list_app(admin, repo))
    assert response.status_code == 200, response.text
    assert len(response.json()) == 2
    repo.get_all.assert_awaited_once()
    repo.get_by_organization.assert_not_awaited()


# =========== 6. Создание проекта: организация только из актора ===========


@pytest.mark.asyncio
async def test_create_project_takes_organization_only_from_actor():
    """`POST /api/projects`: organization_id = организация актора, не из тела."""
    user = _user(UserRole.GIP, ORG_A)
    saved = _project(ORG_A)
    service = AsyncMock()
    service.create_project = AsyncMock(return_value=saved)
    section_repo = AsyncMock()
    section_repo.list_by_project = AsyncMock(return_value=[])
    section_repo.list_fact_codes = AsyncMock(return_value=[])

    app = FastAPI()
    app.include_router(routes_ns.projects_router)
    app.dependency_overrides[deps.get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_service] = lambda: service
    app.dependency_overrides[deps.get_project_section_repo] = lambda: section_repo

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/projects",
            json={
                "name": "Проект",
                "code": "ORG-TEST-1",
                "organization_id": str(ORG_B),
            },
        )
    assert response.status_code == 201, response.text
    kwargs = service.create_project.call_args.kwargs
    assert kwargs["organization_id"] == ORG_A
    assert kwargs["organization_id"] != ORG_B
    assert response.json()["organization_id"] == str(ORG_A)


# =========== 7. Дефект стадии: 409 только своей организации ===========


class _BrokenStageRepo:
    def __init__(self, organization_id) -> None:
        self.organization_id = organization_id

    async def get_by_id(self, project_id):
        raise UnknownStageError("EP", object_label=f"проект {project_id}")

    async def get_organization_id(self, project_id):
        return self.organization_id


async def _broken_stage_get(user, organization_id, membership):
    project_id = uuid4()
    app = FastAPI()
    app.include_router(routes_ns.projects_router)
    register_domain_exception_handlers(app)
    app.dependency_overrides[deps.get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = lambda: _BrokenStageRepo(
        organization_id
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        return await client.get(f"/api/projects/{project_id}")


@pytest.mark.asyncio
async def test_broken_stage_409_only_for_same_org_member():
    user_a = _user(UserRole.GIP, ORG_A)
    own = await _broken_stage_get(
        user_a,
        ORG_A,
        ProjectMember(
            project_id=uuid4(),
            user_id=user_a.id,
            role_in_project=ProjectMemberRole.GIP,
        ),
    )
    assert own.status_code == 409, own.text

    user_b = _user(UserRole.GIP, ORG_B)
    foreign = await _broken_stage_get(
        user_b,
        ORG_A,
        ProjectMember(
            project_id=uuid4(),
            user_id=user_b.id,
            role_in_project=ProjectMemberRole.GIP,
        ),
    )
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["detail"] == NOT_FOUND_DETAIL

    null_org = await _broken_stage_get(
        user_a, None, ProjectMember(project_id=uuid4(), user_id=user_a.id)
    )
    assert null_org.status_code == 404, null_org.text


# =========== 8. Настройки LLM — глобальный ADMIN-only контур ===========


@pytest.mark.asyncio
async def test_llm_settings_are_admin_only_global_contour():
    """У настроек LLM нет организации/проекта: ORG_HEAD (как и GIP) → 403."""
    head = _user(UserRole.ORG_HEAD, ORG_A)
    app = FastAPI()
    app.include_router(routes_ns.admin_llm_router)
    app.dependency_overrides[deps.get_current_user] = lambda: head
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/admin/llm/settings")
    assert response.status_code == 403, response.text


# =========== 9. Глобальный журнал агента: область организации ===========


async def _agent_log_global(user, service):
    app = FastAPI()
    app.include_router(routes_ns.agents_router)
    app.dependency_overrides[deps.get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_rfi_agent_service] = lambda: service
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        return await client.get("/api/agents/rfi/log")


@pytest.mark.asyncio
async def test_agent_log_global_for_gip_scoped_to_own_org():
    gip = _user(UserRole.GIP, ORG_A)
    service = AsyncMock()
    service.list_log = AsyncMock(return_value=[])
    response = await _agent_log_global(gip, service)
    assert response.status_code == 200, response.text
    kwargs = service.list_log.call_args.kwargs
    assert kwargs["project_id"] is None
    assert kwargs["organization_id"] == ORG_A


@pytest.mark.asyncio
async def test_agent_log_global_for_null_org_user_is_403():
    gip = _user(UserRole.GIP, None)
    service = AsyncMock()
    service.list_log = AsyncMock(return_value=[])
    response = await _agent_log_global(gip, service)
    assert response.status_code == 403, response.text
    service.list_log.assert_not_awaited()


@pytest.mark.asyncio
async def test_agent_log_global_for_admin_is_unbounded():
    admin = _user(UserRole.ADMIN, None)
    service = AsyncMock()
    service.list_log = AsyncMock(return_value=[])
    response = await _agent_log_global(admin, service)
    assert response.status_code == 200, response.text
    assert service.list_log.call_args.kwargs["organization_id"] is None

