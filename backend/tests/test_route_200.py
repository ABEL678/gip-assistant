"""По одному GET на каждый из 20 роутеров с валидным токеном (6.1).

Долг №1, батч 2 (ветка `fix/gip-isolation-batch2`): модуль **переклассифицирован
и переведён**. Изначально он проверял только доступность роута (валидный токен →
200) и ничего не говорил об изоляции, хотя держал приложение с заглушённым
`enforce_ownership`. Теперь гвард живой: подменены только актор, сессия и
репозитории, которые гвард читает (`project`, `project_member`, `decision`,
`document`, `premise`). Это сохраняет исходный смысл (каждый роутер собирается
и отдаёт 200) и добавляет доказательство изоляции: тот же список маршрутов
проходит **парно** — участник → 200, актор без членства → 404 с телом
`NOT_FOUND_DETAIL` от гварда. Плюс мета-тест «гвард не заглушён».

Исключение — маршруты без владельца в пути (`document_types`, `projects`):
гвард для них fail-open по устройству (глобальный справочник и список проектов,
который фильтрует сервис), поэтому 404 они не отдают. Это зафиксировано явным
перечнем `FAIL_OPEN`, а не подгонкой ожиданий в цикле.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
from backend.tests.auth_test_utils import DEFAULT_ORG

CASES = [
    ("actions", "/api/projects/{id}/actions", deps.get_action_service, "list_by_project"),
    ("decision_links", "/api/projects/{id}/decision-links", deps.get_decision_link_service, "list_by_project"),
    ("decision_norms", "/api/decisions/{id}/norms", deps.get_decision_norm_service, "list_norms_by_decision"),
    ("decisions", "/api/projects/{id}/decisions", deps.get_decision_service, "list_by_project"),
    ("document_links", "/api/documents/{id}/links", deps.get_document_link_service, "list_by_source"),
    ("document_types", "/api/document-types", deps.get_document_type_service, "list_all"),
    ("document_versions", "/api/documents/{id}/versions", deps.get_document_version_service, "list_by_document"),
    ("documents", "/api/projects/{id}/documents", deps.get_document_service, "list_by_project"),
    ("entity_types", "/api/projects/{id}/entity-types", deps.get_entity_type_service, "list_by_project"),
    ("goals", "/api/projects/{id}/goals", deps.get_goal_service, "list_by_project"),
    ("import_excel", "/api/projects/{id}/import-logs", deps.get_import_log_repo, "get_by_project"),
    ("matrix", "/api/projects/{id}/matrix", deps.get_cross_task_repo, "get_by_project"),
    ("norms", "/api/projects/{id}/norms", deps.get_norm_service, "list_by_project"),
    ("premises", "/api/projects/{id}/premises", deps.get_premise_service, "list_by_project"),
    ("project_standards", "/api/premises/{id}/standards", deps.get_project_standard_service, "list_by_premise"),
    ("projects", "/api/projects", deps.get_project_repo, "get_all"),
    ("results", "/api/projects/{id}/results", deps.get_result_service, "list_by_project"),
    ("revisions", "/api/documents/{id}/revisions", deps.get_revision_service, "list_by_document"),
    ("rfis", "/api/projects/{id}/rfis", deps.get_rfi_service, "list_by_project"),
    ("tasks", "/api/projects/{id}/tasks", deps.get_task_repo, "get_by_project"),
]

#: Маршруты без path/query-параметра владельца: гвард их пропускает
#: (fail-open в `adapters/api/access.py` — справочник типов документов и
#: список проектов, который фильтруется сервисом по членству).
FAIL_OPEN = frozenset({"document_types", "projects"})

#: Роль актора в изоляционных кейсах — ГИП: проходит и `get_current_user`, и
#: ролевой гейт на чтение, поэтому 404 приходит именно от гварда изоляции.
ACTOR_ROLE = UserRole.GIP


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _project(project_id) -> Project:
    return Project(
        id=project_id,
        name="P",
        code="P",
        owner_user_id=uuid4(),
        organization_id=DEFAULT_ORG,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _project_repo_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует."""

    async def _get_by_id(project_id):
        return _project(project_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _member_repo_stub(has_membership: bool) -> AsyncMock:
    """Членство актора: `True` — в проекте запроса, `False` — нигде."""

    async def _get_by_project_and_user(project_id, user_id):
        if not has_membership:
            return None
        return ProjectMember(
            project_id=project_id,
            user_id=user_id,
            role_in_project=ProjectMemberRole.GIP,
        )

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


def _project_backed_repo_stub() -> AsyncMock:
    """Репозиторий ресурса для гварда: ресурс существует в своём проекте."""

    async def _get_by_id(resource_id):
        return SimpleNamespace(id=resource_id, project_id=uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    name: str,
    holder,
    *,
    actor: User,
    has_membership: bool,
    mock,
) -> FastAPI:
    """Приложение из одного роутера: живой гвард, мок сервиса по CASES."""
    app = FastAPI()
    app.include_router(getattr(routes_ns, f"{name}_router"))

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(has_membership)
    )
    app.dependency_overrides[deps.get_decision_repo] = _project_backed_repo_stub
    app.dependency_overrides[deps.get_document_repo] = _project_backed_repo_stub
    app.dependency_overrides[deps.get_premise_repo] = _project_backed_repo_stub

    app.dependency_overrides[holder] = lambda: mock
    return app


def _mock_service(method: str) -> AsyncMock:
    mock = AsyncMock()
    setattr(mock, method, AsyncMock(return_value=[]))
    return mock


def _actor(role: UserRole) -> User:
    return User(id=uuid4(), name="member", role=role, organization_id=DEFAULT_ORG)


def _client(app: FastAPI) -> AsyncClient:
    """AsyncClient на ASGITransport (FastAPI 0.143.x + TestClient несовместимы)."""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize("name,path,holder,method", CASES)
@pytest.mark.asyncio
async def test_router_200_with_token(name, path, holder, method):
    """Участник проекта получает 200 на каждый из 20 роутеров."""
    app = _app(
        name,
        holder,
        actor=_actor(ACTOR_ROLE),
        has_membership=True,
        mock=_mock_service(method),
    )

    async with _client(app) as client:
        response = await client.get(path.format(id=uuid4()))

    assert response.status_code == 200, (name, response.text)


@pytest.mark.parametrize("name,path,holder,method", CASES)
@pytest.mark.asyncio
async def test_router_404_without_membership(name, path, holder, method):
    """Актор без членства: 404 от гварда изоляции на том же списке роутеров.

    Исключение — `FAIL_OPEN`: у этих маршрутов в пути нет владельца, гвард
    пропускает их по устройству (глобальный справочник / список проектов).
    Проверка не ослаблена: для всех остальных 18 роутеров ожидается ровно
    тело гварда, а не «любой отказ».
    """
    app = _app(
        name,
        holder,
        actor=_actor(ACTOR_ROLE),
        has_membership=False,
        mock=_mock_service(method),
    )

    async with _client(app) as client:
        response = await client.get(path.format(id=uuid4()))

    if name in FAIL_OPEN:
        assert response.status_code == 200, (name, response.text)
        return
    assert response.status_code == 404, (name, response.text)
    assert response.json()["detail"] == NOT_FOUND_DETAIL, name


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку
    (`apply_auth_overrides`) или снимет гвард с роутера: тогда кейс
    `test_router_404_without_membership` перестанет что-либо доказывать.
    """
    app = _app(
        "actions",
        deps.get_action_service,
        actor=_actor(ACTOR_ROLE),
        has_membership=True,
        mock=_mock_service("list_by_project"),
    )

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    for router_name, _, _, _ in CASES:
        router = getattr(routes_ns, f"{router_name}_router")
        router_guards = {item.dependency for item in router.dependencies}
        assert enforce_ownership in router_guards, (
            f"роутер {router_name} потерял гвард изоляции: кейсы модуля "
            "перестанут что-либо доказывать"
        )

