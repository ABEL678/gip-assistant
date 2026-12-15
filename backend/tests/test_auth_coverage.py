"""Покрытие Auth-контура 6.1: 401 по роутерам, роли, policy, openapi."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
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
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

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
    ("root_causes", "/api/projects/{id}/root-causes"),
    ("tasks", "/api/projects/{id}/tasks"),
]


def _collect_operations() -> list[tuple[str, str]]:
    """Все route-операции 20 роутеров (118): method + шаблон пути.

    118 — после `POST /api/premises/{id}/acknowledge` (признак
    `Premise.notified`, DOMAIN.md §4.4.1); было 117.
    """
    from backend.src.adapters.api import routes as routes_ns

    operations = []
    for name, _ in ROUTES:
        for route in getattr(routes_ns, f"{name}_router").routes:
            path = getattr(route, "path", "")
            methods = getattr(route, "methods", None)
            if not path.startswith("/api/") or not methods:
                continue
            for method in sorted(methods - {"HEAD", "OPTIONS"}):
                operations.append((method, path))
    return operations


ROUTE_OPERATIONS = _collect_operations()


def _path_url(template: str) -> str:
    url = template
    url = url.replace("{code}", "CODE")
    for token in ("{id}", "{guid}", "{project_id}", "{document_id}"):
        url = url.replace(token, str(uuid4()))
    # Остальные path-параметры — UUID.
    while "{" in url:
        start = url.index("{")
        end = url.index("}", start)
        url = url[:start] + str(uuid4()) + url[end + 1 :]
    return url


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


def test_collected_121_operations() -> None:
    """Счёт операций закреплён: новый маршрут обязан быть под AUTH_GUARDED.

    118 → 121 в пакете 1 методик (шаги 1.2, 1.4): `GET/PUT
    /api/tasks/{task_id}/roles` и `GET /api/projects/{project_id}/
    priority-matrix`. Если счёт разошёлся — решите, нужен ли новому маршруту
    JWT, и обновите это число вместе с `ROUTES` выше.

    121 → 129 в пакете 2 методик: роутер `root_causes` — 8 операций
    (3 дерева причин + 5 корректирующих действий). Разбор цикла
    (`GET /api/release-stages/{release_stage_id}/cycle-review`) живёт в
    роутере `release_stages`, который в этот список не входит (он под
    `AUTH_GUARDED`, но без `ROLE_GUARD`).
    """
    assert len(ROUTE_OPERATIONS) == 129


@pytest.mark.parametrize("method,path", ROUTE_OPERATIONS)
async def test_every_operation_requires_token(method: str, path: str) -> None:
    app = _app_no_auth()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.request(method, _path_url(path))
    assert response.status_code == 401, (method, path, response.text)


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
    """Политика доступа (R2.3): членство даёт доступ, владелец колонки — нет."""
    owner_id = uuid4()
    owner = User(id=owner_id, name="owner")
    admin = User(name="admin", role=UserRole.ADMIN)
    project = Project(name="p", code="P", owner_user_id=owner_id)
    membership = ProjectMember(
        project_id=project.id,
        user_id=owner_id,
        role_in_project=ProjectMemberRole.GIP,
    )
    assert can_access_project(project, owner, membership)
    assert can_access_project(project, admin, None)
    foreign = User(name="foreign")
    assert not can_access_project(project, foreign, None)
    # Колонка владельца доступа не даёт: основание — только членство.
    assert not can_access_project(project, owner, None)
    with pytest.raises(AccessDeniedError):
        ensure_access(project, foreign, None)


def test_legacy_project_only_admin() -> None:
    """Проект без членства (легаси, `owner_user_id IS NULL`) видит только ADMIN."""
    admin = User(name="admin", role=UserRole.ADMIN)
    member = User(name="member")
    project = Project(name="legacy", code="L")
    assert can_access_project(project, admin, None)
    assert not can_access_project(project, member, None)
