"""Route-level изоляция: чужой → 403, нет → 404, admin — всё (6.1)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole


def _project(owner_id, *, name="P"):
    return Project(
        id=uuid4(),
        name=name,
        code="P",
        owner_user_id=owner_id,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _app(router, user):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user

    async def _empty():
        yield None

    app.dependency_overrides[deps.get_db_session] = _empty
    return app


async def _get(app, path):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path)


@pytest.mark.asyncio
async def test_project_foreign_403_and_missing_404():
    member = User(id=uuid4(), name="m")
    foreign = _project(uuid4())

    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_id.return_value = foreign
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    assert (await _get(app, f"/api/projects/{foreign.id}")).status_code == 403

    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_id.return_value = None
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    assert (await _get(app, f"/api/projects/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_admin_sees_foreign_project():
    # Привилегия администратора — роль `ADMIN` (R2.x: флаг `is_admin` в
    # проверках прав не читается, поэтому тест-пользователь получает роль).
    admin = User(id=uuid4(), name="a", role=UserRole.ADMIN)
    project = _project(uuid4())
    app = _app(routes_ns.projects_router, admin)
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    response = await _get(app, f"/api/projects/{project.id}")
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_list_projects_filters_foreign_for_member():
    member = User(id=uuid4(), name="m")
    own = _project(member.id, name="Own")
    app = _app(routes_ns.projects_router, member)
    repo = AsyncMock()
    repo.get_by_owner.return_value = [own]
    app.dependency_overrides[deps.get_project_repo] = lambda: repo
    response = await _get(app, "/api/projects")
    assert response.status_code == 200
    assert [p["name"] for p in response.json()] == ["Own"]
    repo.get_by_owner.assert_awaited_once()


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
async def test_child_foreign_403(router_name, path, param, repo_getter, attr):
    member = User(id=uuid4(), name="m")
    project = Project(id=uuid4(), name="P", code="P", owner_user_id=uuid4())
    entity = SimpleNamespace(**{attr: project.id})
    app = _app(getattr(routes_ns, f"{router_name}_router"), member)
    app.dependency_overrides[repo_getter] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=entity)
    )
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    assert (
        await _get(app, path.format(**{param: uuid4()}))
    ).status_code == 403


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
async def test_revision_foreign_403():
    member = User(id=uuid4(), name="m")
    project = Project(id=uuid4(), name="P", code="P", owner_user_id=uuid4())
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
    assert (await _get(app, f"/api/revisions/{uuid4()}")).status_code == 403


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
