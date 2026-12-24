"""Покрытие Auth-контура 6.1: 401 по роутерам, роли, policy, openapi."""

import inspect
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute

from backend.src.adapters.api.access import (
    enforce_ownership,
    require_gip_or_admin,
    require_permission,
)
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
from backend.src.domain.services.rfi_agent_service import RfiAgentService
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
    ("tasks", "/api/projects/{id}/tasks"),
]

#: Реестр новых маршрутов волны 0 (G-B05/G-B06): method, шаблон пути, класс
#: требуемой авторизации, ожидается ли `ROLE_GUARD` на роутере/маршруте.
#:
#: Классы (все — НЕ public; аноним получает 401 от `get_current_user`):
#:   ``member_read``  — JWT + членство в проекте (AUTH_GUARDED), чтение;
#:   ``member_write`` — JWT + членство + ROLE_GUARD (запись, OBSERVER → 403);
#:   ``gip_admin``    — JWT + членство + только ГИП/ADMIN (остальные → 403).
#:
#: `release_stages` не объявляет ROLE_GUARD (запись там точечная, через
#: require_gip_or_admin; см. `ROUTERS_WITHOUT_ROLE_GUARD` в
#: test_permission_gate.py) — его новый GET-маршрут transitions только читает.
WAVE0_ROUTES = [
    (
        "POST",
        "/api/projects/{project_id}/agents/rfi/run",
        "member_write",
        True,
    ),
    (
        "GET",
        "/api/projects/{project_id}/agents/rfi/proposals",
        "member_read",
        True,
    ),
    (
        "POST",
        "/api/projects/{project_id}/agents/rfi/proposals/confirm",
        "gip_admin",
        True,
    ),
    (
        "POST",
        "/api/projects/{project_id}/agents/rfi/proposals/reject",
        "gip_admin",
        True,
    ),
    (
        "GET",
        "/api/projects/{project_id}/decision-journal",
        "member_read",
        True,
    ),
    (
        "GET",
        "/api/management-decisions/{decision_id}/transitions",
        "member_read",
        False,
    ),
    (
        "POST",
        "/api/projects/{project_id}/goals/proposals/reject",
        "member_write",
        True,
    ),
    (
        "POST",
        "/api/projects/{project_id}/decisions/proposals/reject",
        "member_write",
        True,
    ),
    (
        "POST",
        "/api/projects/{project_id}/rfis/proposals/reject",
        "member_write",
        True,
    ),
    (
        "POST",
        "/api/rfis/{rfi_id}/escalate",
        "gip_admin",
        True,
    ),
]

#: Для этих `gip_admin`-маршрутов роль сужает доменный сервис: обработчик
#: передаёт актора в `service.<method>(..., user=current_user)`, а сервис
#: начинается с `self._require_decider(user)` (ГИП или ADMIN, иначе
#: PermissionError → 403). Остальные gip_admin-маршруты вызывают
#: `require_gip_or_admin(current_user)` прямо в обработчике.
WAVE0_DECIDER_SERVICE_ROUTES = {
    (
        "POST",
        "/api/projects/{project_id}/agents/rfi/proposals/confirm",
    ): RfiAgentService.confirm,
    (
        "POST",
        "/api/projects/{project_id}/agents/rfi/proposals/reject",
    ): RfiAgentService.reject,
}

_WAVE0_AUTH_LEVELS = frozenset({"member_read", "member_write", "gip_admin"})


def _collect_operations() -> list[tuple[str, str]]:
    """Все route-операции 20 роутеров (121): method + шаблон пути.

    121 — после G-B05/G-B06: добавлены `POST .../goals/proposals/reject`,
    `POST .../decisions/proposals/reject`, `POST .../rfis/proposals/reject`
    (журнал отклонённых предложений); было 118 (117 + acknowledge).
    Новые роутеры волны 0 вне этого списка — в реестре `WAVE0_ROUTES`.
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
    assert len(ROUTE_OPERATIONS) == 121


def _all_api_routes():
    """(имя роутера, router, APIRoute) по всем API-роутерам как в main.py."""
    from backend.src.adapters.api import routes as routes_ns

    for name in routes_ns.__all__:
        router = getattr(routes_ns, name)
        for route in router.routes:
            if isinstance(route, APIRoute) and route.path.startswith("/api/"):
                yield name, router, route


def _wave0_route(method: str, path: str) -> APIRoute:
    matches = [
        route
        for _name, _router, route in _all_api_routes()
        if route.path == path and method in route.methods
    ]
    assert len(matches) == 1, (
        f"{method} {path}: ожидался ровно один маршрут, найдено {len(matches)}"
    )
    return matches[0]


def _dependency_calls(route: APIRoute) -> set[object]:
    """Все callables в дереве зависимостей маршрута (включая роутерные)."""

    def walk(dependant):
        for dep in dependant.dependencies:
            yield dep.call
            yield from walk(dep)

    return set(walk(route.dependant))


@pytest.mark.parametrize("method,path,auth,role_guard", WAVE0_ROUTES)
def test_wave0_route_is_registered_and_guarded(
    method: str,
    path: str,
    auth: str,
    role_guard: bool,
) -> None:
    """Каждый новый маршрут волны 0 существует и несёт объявленный guard."""
    assert auth in _WAVE0_AUTH_LEVELS
    route = _wave0_route(method, path)
    calls = _dependency_calls(route)
    # 401 без Bearer и изоляция по членству проекта.
    assert get_current_user in calls, (method, path)
    assert enforce_ownership in calls, (method, path)
    # Ролевая матрица: у member_* и gip_admin (кроме release_stages) — есть.
    assert (require_permission in calls) is role_guard, (method, path)


@pytest.mark.parametrize(
    "method,path,auth,role_guard",
    [row for row in WAVE0_ROUTES if row[2] == "gip_admin"],
)
def test_wave0_gip_admin_routes_enforce_gip_or_admin(
    method: str,
    path: str,
    auth: str,
    role_guard: bool,
) -> None:
    """gip_admin-маршрут действительно сужен до ГИП/ADMIN (а не только JWT)."""
    route = _wave0_route(method, path)
    handler_src = inspect.getsource(inspect.unwrap(route.endpoint))
    service_fn = WAVE0_DECIDER_SERVICE_ROUTES.get((method, path))
    if service_fn is not None:
        service_name = service_fn.__name__
        assert f"service.{service_name}(" in handler_src, (method, path)
        assert "user=current_user" in handler_src, (method, path)
        service_src = inspect.getsource(inspect.unwrap(service_fn))
        assert "self._require_decider(user)" in service_src, (method, path)
    else:
        # Ручная эскалация RFI: require_gip_or_admin(current_user) в теле.
        assert "require_gip_or_admin(current_user)" in handler_src, (
            method,
            path,
        )


def test_wave0_gip_admin_guard_rejects_non_gip_roles() -> None:
    """Прямой guard эскалации и доменный решатель — ГИП/ADMIN, не шире."""
    for role in (
        UserRole.OBSERVER,
        UserRole.GROUP_LEAD,
        UserRole.ORG_HEAD,
    ):
        outsider = User(name="outsider", role=role)
        with pytest.raises(HTTPException) as exc_info:
            require_gip_or_admin(outsider)
        assert exc_info.value.status_code == 403
        with pytest.raises(PermissionError):
            RfiAgentService._require_decider(outsider)
    for role in (UserRole.GIP, UserRole.ADMIN):
        decider = User(name="decider", role=role)
        require_gip_or_admin(decider)
        RfiAgentService._require_decider(decider)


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
    org = uuid4()
    owner = User(id=owner_id, name="owner", organization_id=org)
    admin = User(name="admin", role=UserRole.ADMIN)
    project = Project(
        name="p", code="P", owner_user_id=owner_id, organization_id=org
    )
    membership = ProjectMember(
        project_id=project.id,
        user_id=owner_id,
        role_in_project=ProjectMemberRole.GIP,
    )
    assert can_access_project(project, owner, membership)
    assert can_access_project(project, admin, None)
    foreign = User(name="foreign", organization_id=org)
    assert not can_access_project(project, foreign, None)
    # Колонка владельца доступа не даёт: основание — только членство.
    assert not can_access_project(project, owner, None)
    with pytest.raises(AccessDeniedError):
        ensure_access(project, foreign, None)


def test_legacy_project_only_admin() -> None:
    """Проект без членства (легаси, `owner_user_id IS NULL`) видит только ADMIN."""
    admin = User(name="admin", role=UserRole.ADMIN)
    org = uuid4()
    member = User(name="member", organization_id=org)
    project = Project(name="legacy", code="L", organization_id=org)
    assert can_access_project(project, admin, None)
    assert not can_access_project(project, member, None)
