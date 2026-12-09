"""Покрытие Auth-контура 6.1: 401 по роутерам, роли, policy, openapi."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User
from backend.src.domain.ports.token_service_port import (
    InvalidTokenError,
    RefreshTokenClaims,
)
from backend.src.domain.services.auth_service import AuthService
from backend.src.domain.services.project_access import (
    AccessDeniedError,
    can_access_project,
    ensure_access,
)

# Одна GET-операция на каждый из 20 роутеров §3.1.
ROUTES = [
    ("actions", "/api/projects/{id}/actions"),
    ("decision_links", "/api/projects/{id}/decision-links"),
    ("decision_norms", "/api/decisions/{id}/norms"),
    ("decisions", "/api/projects/{id}/decisions"),
    ("document_links", "/api/documents/{id}/links"),
    ("document_types", "/api/document-types"),
    ("document_versions", "/api/documents/{id}/versions"),
    ("documents", "/api/projects/{id}/documents"),
    ("entity_types", "/api/projects/{id}/entity-types"),
    ("goals", "/api/projects/{id}/goals"),
    ("import_excel", "/api/projects/{id}/import-logs"),
    ("matrix", "/api/projects/{id}/matrix"),
    ("norms", "/api/projects/{id}/norms"),
    ("premises", "/api/projects/{id}/premises"),
    ("project_standards", "/api/premises/{id}/standards"),
    ("projects", "/api/projects"),
    ("results", "/api/projects/{id}/results"),
    ("revisions", "/api/documents/{id}/revisions"),
    ("rfis", "/api/projects/{id}/rfis"),
    ("tasks", "/api/projects/{id}/tasks"),
]


def _app_no_auth() -> FastAPI:
    from backend.src.adapters.api import routes as routes_ns
    from backend.src.adapters.api.dependencies import get_db_session

    app = FastAPI()
    for name, _ in ROUTES:
        app.include_router(getattr(routes_ns, f"{name}_router"))

    async def _empty():
        yield None

    app.dependency_overrides[get_db_session] = _empty
    return app


@pytest.mark.parametrize("name,path", ROUTES)
async def test_router_requires_token(name: str, path: str) -> None:
    app = _app_no_auth()
    url = path.format(id=uuid4())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(url)
    assert response.status_code == 401, (name, response.text)


@pytest.mark.asyncio
async def test_admin_llm_requires_admin() -> None:
    from backend.src.adapters.api.routes.admin_llm import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: User(
        name="member", email="m@example.com"
    )
    # 403 должен отдаваться зависимостью require_admin до сервисов.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/admin/llm/status")
    assert response.status_code == 403


def test_openapi_has_no_password_hash() -> None:
    from backend.src.main import app

    schema = app.openapi()
    assert "password_hash" not in str(schema)


class _Tokens:
    def __init__(self) -> None:
        self.jti = uuid4()

    def decode_refresh_token(self, token):
        if token != "good":
            raise InvalidTokenError()
        return RefreshTokenClaims(
            uuid4(),
            self.jti,
            datetime.now(UTC) + timedelta(days=1),
        )

    def create_access_token(self, user_id):
        return "access"

    def create_refresh_token(self, user_id):
        return "refresh"


class _Users:
    async def get_by_id(self, user_id):
        return User(id=user_id, name="u", email="u@example.com")


class _Revoked:
    def __init__(self):
        self.seen = set()

    async def revoke_if_absent(self, jti, **kwargs):
        if jti in self.seen:
            return False
        self.seen.add(jti)
        return True

    async def delete_expired(self, now):
        return 0


async def test_refresh_rotation_single_use() -> None:
    tokens = _Tokens()
    revoked = _Revoked()
    service = AuthService(tokens, revoked, _Users())
    assert (await service.refresh("good")).access_token == "access"
    with pytest.raises(InvalidTokenError):
        await service.refresh("good")


def test_project_access_policy() -> None:
    owner_id = uuid4()
    owner = User(id=owner_id, name="owner")
    admin = User(name="admin", is_admin=True)
    project = Project(name="p", code="P", owner_user_id=owner_id)
    assert can_access_project(project, owner)
    assert can_access_project(project, admin)
    foreign = User(name="foreign")
    assert not can_access_project(project, foreign)
    with pytest.raises(AccessDeniedError):
        ensure_access(project, foreign)


def test_legacy_project_only_admin() -> None:
    admin = User(name="admin", is_admin=True)
    member = User(name="member")
    project = Project(name="legacy", code="L")
    assert can_access_project(project, admin)
    assert not can_access_project(project, member)
