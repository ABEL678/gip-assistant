"""Route-level изоляция по членству: свой → 200, чужой → 404, admin — всё.

Переезд R2.3: граница проекта — **членство** в `project_members`, а не
`projects.owner_user_id`. Проверки идут через **реальный**
`enforce_ownership` (заглушка `auth_test_utils` здесь не применяется):
подменяются только `get_current_user` и репозитории, поэтому отказ приходит
из политики `domain/services/project_access.py`, а не из мока.

Отказ — 404, а не 403 (fail-closed, правило П-3): тело ответа у «чужого» и у
«несуществующего» проекта совпадает, поэтому по ответу нельзя установить
существование чужого проекта.

Колонка `owner_user_id` в решении об доступе не участвует: кейс
`test_owner_column_alone_grants_nothing` — регресс на возврат владельческой
проверки (при возврате он получает 200 и падает).
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

#: Организация акторов и проектов (G-B07: NULL организация → отказ; positive
#: кейсы обязаны быть в одной организации).
ORG = uuid4()


def _project(owner_id, *, name="P"):
    return Project(
        id=uuid4(),
        name=name,
        code="P",
        owner_user_id=owner_id,
        organization_id=ORG,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _membership(project_id, user_id, role=ProjectMemberRole.GIP):
    """Строка `project_members` — единственное основание доступа (R2.3)."""
    return ProjectMember(
        project_id=project_id,
        user_id=user_id,
        role_in_project=role,
    )


def _app(router, user, *, membership=None):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user

    async def _empty():
        yield None

    app.dependency_overrides[deps.get_db_session] = _empty
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    return app


async def _get(app, path):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path)


@pytest.mark.asyncio
async def test_member_sees_own_project():
    """Участник видит свой проект: основание — членство, роль любая."""
    member = User(
        id=uuid4(), name="m", role=UserRole.OBSERVER, organization_id=ORG
    )
    project = _project(uuid4())  # владелец в колонке — другой человек
    app = _app(
        routes_ns.projects_router,
        member,
        membership=_membership(project.id, member.id, ProjectMemberRole.OBSERVER),
    )
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    app.dependency_overrides[deps.get_project_repo] = lambda: repo

    response = await _get(app, f"/api/projects/{project.id}")

    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(project.id)


@pytest.mark.asyncio
async def test_non_member_gets_404_not_403():
    """Нет членства — 404, и тело то же, что у несуществующего проекта."""
    member = User(id=uuid4(), name="m", organization_id=ORG)
    foreign = _project(uuid4())

    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_id.return_value = foreign
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    denied = await _get(app, f"/api/projects/{foreign.id}")
    assert denied.status_code == 404, denied.text
    assert denied.json()["detail"] == NOT_FOUND_DETAIL

    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_id.return_value = None
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    missing = await _get(app, f"/api/projects/{uuid4()}")
    assert missing.status_code == 404
    # Существование проекта не определяется по ответу: тела совпадают.
    assert missing.json() == denied.json()


@pytest.mark.asyncio
async def test_owner_column_alone_grants_nothing():
    """Регресс R2.3: `owner_user_id == user.id` без членства доступа не даёт.

    Пока изоляция читает колонку владельца, кейс получает 200 и падает.
    """
    owner = User(
        id=uuid4(), name="owner", role=UserRole.GIP, organization_id=ORG
    )
    project = _project(owner.id)  # колонка владельца указывает на актора
    app = _app(routes_ns.projects_router, owner)  # членства нет
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    app.dependency_overrides[deps.get_project_repo] = lambda: repo

    response = await _get(app, f"/api/projects/{project.id}")

    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_admin_sees_foreign_project():
    """`ADMIN` видит любой проект: привилегия в политике, а не в обход гварда."""
    admin = User(id=uuid4(), name="a", role=UserRole.ADMIN)
    project = _project(uuid4())
    app = _app(routes_ns.projects_router, admin)  # членства у админа нет
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    response = await _get(app, f"/api/projects/{project.id}")
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_list_projects_selects_by_membership():
    """Список проектов — выборка по членству, а не по владельцу (R2.3)."""
    member = User(id=uuid4(), name="m", organization_id=ORG)
    own = _project(member.id, name="Own")
    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_member.return_value = [own]
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    response = await _get(app, "/api/projects")
    assert response.status_code == 200
    assert [p["name"] for p in response.json()] == ["Own"]
    repo.get_by_member.assert_awaited_once()
    assert repo.get_by_member.await_args.args[0] == member.id
    repo.get_by_owner.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_projects_admin_sees_all():
    """`ADMIN` в списке получает `get_all`, а не выборку по членству."""
    admin = User(id=uuid4(), name="a", role=UserRole.ADMIN)
    app = _app(routes_ns.projects_router, admin)
    repo = AsyncMock()
    repo.get_all.return_value = [_project(uuid4())]
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    response = await _get(app, "/api/projects")
    assert response.status_code == 200
    repo.get_all.assert_awaited_once()
    repo.get_by_member.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "router_name,path,param,repo_getter,attr",
    [
        ("documents", "/api/documents/{document_id}", "document_id", deps.get_document_repo, "project_id"),
        ("goals", "/api/goals/{goal_id}", "goal_id", deps.get_goal_repo, "project_id"),
        ("decisions", "/api/decisions/{decision_id}", "decision_id", deps.get_decision_repo, "project_id"),
        ("tasks", "/api/tasks/{task_id}", "task_id", deps.get_task_repo, "project_id"),
        ("premises", "/api/premises/{premise_id}", "premise_id", deps.get_premise_repo, "project_id"),
    ],
)
async def test_child_foreign_404(router_name, path, param, repo_getter, attr):
    """Дочерний ресурс чужого проекта: 404 из политики по членству."""
    member = User(id=uuid4(), name="m", organization_id=ORG)
    project = Project(
        id=uuid4(),
        name="P",
        code="P",
        owner_user_id=uuid4(),
        organization_id=ORG,
    )
    entity = SimpleNamespace(**{attr: project.id})
    app = _app(getattr(routes_ns, f"{router_name}_router"), member)
    app.dependency_overrides[repo_getter] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=entity)
    )
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    response = await _get(app, path.format(**{param: uuid4()}))
    assert response.status_code == 404, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "router_name,path,param,repo_getter",
    [
        ("documents", "/api/documents/{document_id}", "document_id", deps.get_document_repo),
        ("goals", "/api/goals/{goal_id}", "goal_id", deps.get_goal_repo),
        ("decisions", "/api/decisions/{decision_id}", "decision_id", deps.get_decision_repo),
        ("tasks", "/api/tasks/{task_id}", "task_id", deps.get_task_repo),
        ("premises", "/api/premises/{premise_id}", "premise_id", deps.get_premise_repo),
    ],
)
async def test_child_missing_404(router_name, path, param, repo_getter):
    member = User(id=uuid4(), name="m")
    app = _app(getattr(routes_ns, f"{router_name}_router"), member)
    app.dependency_overrides[repo_getter] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=None)
    )
    assert (
        await _get(app, path.format(**{param: uuid4()}))
    ).status_code == 404


@pytest.mark.asyncio
async def test_revision_missing_404():
    member = User(id=uuid4(), name="m")
    app = _app(routes_ns.revisions_router, member)
    app.dependency_overrides[deps.get_revision_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=None)
    )
    assert (await _get(app, f"/api/revisions/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_revision_foreign_404():
    member = User(id=uuid4(), name="m", organization_id=ORG)
    project = Project(
        id=uuid4(),
        name="P",
        code="P",
        owner_user_id=uuid4(),
        organization_id=ORG,
    )
    document = SimpleNamespace(project_id=project.id)
    revision = SimpleNamespace(document_id=uuid4())
    app = _app(routes_ns.revisions_router, member)
    app.dependency_overrides[deps.get_revision_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=revision)
    )
    app.dependency_overrides[deps.get_document_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=document)
    )
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    assert (await _get(app, f"/api/revisions/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_invalid_query_uuid_422():
    member = User(id=uuid4(), name="m")
    app = _app(routes_ns.release_stages_router, member)
    response = await _get(app, "/api/release-stages?project_id=abc")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_document_type_mutation_admin_only():
    member = User(id=uuid4(), name="m")
    app = _app(routes_ns.document_types_router, member)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/document-types",
            json={"code": "X", "name": "X"},
        )
    assert response.status_code == 403
