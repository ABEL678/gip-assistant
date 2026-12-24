"""Тесты роутов DecisionLink (15 тестов).

httpx.AsyncClient + ASGITransport, отдельный FastAPI app,
мок сервиса через dependency_overrides.

Долг №1, батч 2 (ветка `fix/gip-isolation-batch2`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены обе ветки гварда, которые
встречаются в маршрутах модуля: `project_id` (список/создание связи проекта),
`link_id` (связь по id, удаление) и `decision_id` (связи решения). Отказ
изоляции проверяется парными кейсами («участник → 200/201/204» и «чужой →
404 с телом `NOT_FOUND_DETAIL`»), плюс мета-тест «гвард не заглушён».
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_decision_link_service,
)
from backend.src.adapters.api.routes.decision_links import (
    router as decision_links_router,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    DecisionLinkType,
    ProjectMemberRole,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]` пропускает его и на чтение, и на запись,
# поэтому 404 в негативном кейсе приходит именно от гварда изоляции, а не от
# ролевого гейта (ср. риск 6 отчёта по инвентаризации).
ACTOR_ROLE = UserRole.GIP

#: «Членство в любом проекте» — фейк для бизнес-кейсов модуля: они проверяют
#: форму ответа, а не изоляцию. Изоляционные кейсы обязаны передавать
#: конкретный id проекта, иначе негатив ничего не доказывает.
_PERMISSIVE = object()

#: (метод, суффикс пути, JSON-тело, ожидаемый код для участника) —
#: операции над связью (ветка гварда `link_id`).
LINK_OPERATIONS = [
    ("GET", "", None, 200),
    ("DELETE", "", None, 204),
]

#: Те же операции в разрезе проекта (ветка гварда `project_id`).
PROJECT_LINK_OPERATIONS = [
    ("GET", "", None, 200),
    (
        "POST",
        "",
        None,  # тело подставляется в кейсе: нужны валидные UUID решений
        201,
    ),
]

#: Связи решения (ветка гварда `decision_id`).
DECISION_LINK_OPERATIONS = [
    ("GET", "", None, 200),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _project(project_id: UUID) -> Project:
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


def _member_repo_stub(scope) -> AsyncMock:
    """Членство актора: `_PERMISSIVE` — везде, id проекта — только там, None — нигде.

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект (мутация «членство всем»), обязан ронять
    негативные кейсы.
    """

    async def _get_by_project_and_user(project_id, user_id):
        if scope is _PERMISSIVE or project_id == scope:
            return ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


def _link_repo_stub(link=None) -> AsyncMock:
    """Репозиторий связи для гварда.

    `link` задан — гвард видит ровно эту связь (так проверяется отказ по её
    проекту); иначе связь «существует» с запрошенным id — бизнес-кейсы модуля
    проверяют сервис, а не отсутствие строки.
    """
    if link is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=link))

    async def _get_by_id(link_id):
        return _make_link(id=link_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _decision_repo_stub(project_id: UUID | None = None) -> AsyncMock:
    """Репозиторий решения для гварда: решение в заданном (или случайном) проекте."""

    async def _get_by_id(decision_id):
        return SimpleNamespace(id=decision_id, project_id=project_id or uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    link=None,
    decision_project_id: UUID | None = None,
) -> FastAPI:
    """Приложение из роутера связей решений с живым гвардом."""
    app = FastAPI()
    app.include_router(decision_links_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_decision_link_repo] = lambda: (
        _link_repo_stub(link)
    )
    app.dependency_overrides[deps.get_decision_repo] = lambda: (
        _decision_repo_stub(decision_project_id)
    )

    app.dependency_overrides[get_decision_link_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _create_body() -> dict:
    return {
        "from_decision_id": str(uuid4()),
        "to_decision_id": str(uuid4()),
        "link_type": "sequential",
    }


def _make_link(
    id: UUID = None,
    project_id: UUID = None,
    from_id: UUID = None,
    to_id: UUID = None,
    link_type: DecisionLinkType = DecisionLinkType.SEQUENTIAL,
):
    """Мок доменной сущности DecisionLink (dataclass-like)."""
    link = AsyncMock()
    link.id = id or uuid4()
    link.project_id = project_id or uuid4()
    link.from_decision_id = from_id or uuid4()
    link.to_decision_id = to_id or uuid4()
    link.link_type = link_type
    link.created_at = datetime.now(UTC)
    link.updated_at = datetime.now(UTC)
    return link


class TestDecisionLinksRoutes:
    """Тесты роутов DecisionLink."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный DecisionLinkService."""
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_project = AsyncMock()
        service.list_by_decision = AsyncMock()
        service.create = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_service):
        """AsyncClient с живым гвардом и моками сервисов."""
        app = _app(service=mock_service)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        app.dependency_overrides.clear()

    async def test_list_links_by_project(self, client, mock_service):
        """GET /api/projects/{id}/decision-links — 200, список."""
        project_id = uuid4()
        mock_service.list_by_project.return_value = [_make_link()]

        response = await client.get(f"/api/projects/{project_id}/decision-links")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["link_type"] == "sequential"

    async def test_create_link(self, client, mock_service):
        """POST /api/projects/{id}/decision-links — 201."""
        project_id = uuid4()
        from_id, to_id = uuid4(), uuid4()
        created = _make_link(
            project_id=project_id, from_id=from_id, to_id=to_id
        )
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/decision-links",
            json={
                "from_decision_id": str(from_id),
                "to_decision_id": str(to_id),
                "link_type": "sequential",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["from_decision_id"] == str(from_id)
        assert data["to_decision_id"] == str(to_id)

    async def test_create_self_link_value_error(self, client, mock_service):
        """POST self-link — ValueError из сервиса — 400, не 500."""
        project_id = uuid4()
        mock_service.create.side_effect = ValueError(
            "Решение не может быть связано само с собой"
        )

        response = await client.post(
            f"/api/projects/{project_id}/decision-links",
            json={
                "from_decision_id": str(uuid4()),
                "to_decision_id": str(uuid4()),
                "link_type": "nested",
            },
        )

        assert response.status_code == 400
        assert response.json()["detail"] == "Решение не может быть связано само с собой"

    async def test_get_link_not_found(self, client, mock_service):
        """GET /api/decision-links/{id} — 404 от роута (связи нет в сервисе)."""
        mock_service.get_by_id.return_value = None

        response = await client.get(f"/api/decision-links/{uuid4()}")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"]

    async def test_delete_link(self, client, mock_service):
        """DELETE /api/decision-links/{id} — 204; несуществующий — 404."""
        mock_service.delete.return_value = True
        response = await client.delete(f"/api/decision-links/{uuid4()}")
        assert response.status_code == 204

        mock_service.delete.return_value = False
        response = await client.delete(f"/api/decision-links/{uuid4()}")
        assert response.status_code == 404

    async def test_list_links_by_decision(self, client, mock_service):
        """GET /api/decisions/{id}/links — 200, обе стороны."""
        decision_id = uuid4()
        mock_service.list_by_decision.return_value = [
            _make_link(from_id=decision_id),
            _make_link(to_id=decision_id),
        ]

        response = await client.get(f"/api/decisions/{decision_id}/links")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    # ============================================================
    # Изоляция связей по членству (долг №1, батч 2)
    # ============================================================

    def test_guard_is_not_stubbed(self, mock_service):
        """Защита от повторной тихой заглушки гварда (долг №1).

        Кейс падает, если кто-то снова наденет общий хелпер-заглушку или
        снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
        докажут.
        """
        app = _app(service=mock_service)

        assert enforce_ownership not in app.dependency_overrides
        assert require_permission not in app.dependency_overrides
        router_guards = {item.dependency for item in decision_links_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер связей решений потерял гвард изоляции: изоляционные кейсы "
            "модуля перестанут что-либо доказывать"
        )

    async def test_foreign_decision_link_404(self, mock_service):
        """Чужая связь не видна и не удаляется: 404 с телом гварда.

        Сервис-мок отдаёт «найденную» связь, поэтому при снятой защите кейс
        получает 200/204 и падает — он измеряет именно отказ гварда.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        link = _make_link(project_id=uuid4())
        mock_service.get_by_id.return_value = link
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            link=link,
        )

        for method, suffix, body, _ in LINK_OPERATIONS:
            response = await _request(
                app, method, f"/api/decision-links/{link.id}{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", LINK_OPERATIONS)
    async def test_member_decision_link_allowed(
        self, method, suffix, body, expected, mock_service
    ):
        """Парный кейс: участник проекта проходит те же операции над связью."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        link = _make_link(project_id=project_id)
        mock_service.get_by_id.return_value = link
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            link=link,
        )

        response = await _request(
            app, method, f"/api/decision-links/{link.id}{suffix}", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_decision_links_404(self, mock_service):
        """Список и создание связей чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_link(
            project_id=foreign_project_id
        )
        app = _app(service=mock_service, actor=actor, member_scope=own_project_id)

        for method, suffix, body, _ in PROJECT_LINK_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/projects/{foreign_project_id}/decision-links{suffix}",
                body or _create_body(),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", PROJECT_LINK_OPERATIONS)
    async def test_member_project_decision_links_allowed(
        self, method, suffix, body, expected, mock_service
    ):
        """Парный кейс: связи своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_link(project_id=project_id)
        app = _app(service=mock_service, actor=actor, member_scope=project_id)

        response = await _request(
            app,
            method,
            f"/api/projects/{project_id}/decision-links{suffix}",
            body or _create_body(),
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_decision_links_by_decision_404(self, mock_service):
        """Связи чужого решения — 404 от гварда (ветка `decision_id`)."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        decision_id = uuid4()
        mock_service.list_by_decision.return_value = [_make_link()]
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            decision_project_id=foreign_project_id,
        )

        for method, suffix, body, _ in DECISION_LINK_OPERATIONS:
            response = await _request(
                app, method, f"/api/decisions/{decision_id}/links{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize(
        "method,suffix,body,expected", DECISION_LINK_OPERATIONS
    )
    async def test_member_decision_links_by_decision_allowed(
        self, method, suffix, body, expected, mock_service
    ):
        """Парный кейс: связи своего решения доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        decision_id = uuid4()
        mock_service.list_by_decision.return_value = []
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            decision_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/decisions/{decision_id}/links{suffix}", body
        )

        assert response.status_code == expected, (method, response.text)
