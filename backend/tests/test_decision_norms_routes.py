"""Тесты роутов DecisionNorm (12 тестов).

httpx.AsyncClient + ASGITransport, отдельный FastAPI app,
мок сервиса через dependency_overrides.

Долг №1, батч 2 (ветка `fix/gip-isolation-batch2`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены обе ветки гварда, которые
встречаются в маршрутах модуля: `decision_id` (связь/разрыв/нормы решения) и
`norm_id` (решения нормы). Отказ изоляции проверяется парными кейсами
(«участник → 204/200» и «чужой → 404 с телом `NOT_FOUND_DETAIL`»), плюс
мета-тест «гвард не заглушён».
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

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
    get_decision_norm_service,
)
from backend.src.adapters.api.routes.decision_norms import (
    router as decision_norms_router,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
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

#: (метод, суффикс пути, JSON-тело, ожидаемый код для участника) — операции
#: над парой «решение ↔ норма» (ветка гварда `decision_id`).
DECISION_NORM_OPERATIONS = [
    ("POST", "/{norm_id}", None, 204),
    ("DELETE", "/{norm_id}", None, 204),
    ("GET", "", None, 200),
]

#: Решения нормы (ветка гварда `norm_id`).
DECISIONS_BY_NORM_OPERATIONS = [
    ("GET", "", None, 200),
]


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


def _decision_repo_stub(project_id=None) -> AsyncMock:
    """Репозиторий решения для гварда: решение в заданном (или случайном) проекте."""

    async def _get_by_id(decision_id):
        return SimpleNamespace(id=decision_id, project_id=project_id or uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _norm_repo_stub(project_id=None) -> AsyncMock:
    """Репозиторий нормы для гварда: норма в заданном (или случайном) проекте."""

    async def _get_by_id(norm_id):
        return SimpleNamespace(id=norm_id, project_id=project_id or uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    decision_project_id=None,
    norm_project_id=None,
) -> FastAPI:
    """Приложение из роутера связей «решение ↔ норма» с живым гвардом."""
    app = FastAPI()
    app.include_router(decision_norms_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_decision_repo] = lambda: (
        _decision_repo_stub(decision_project_id)
    )
    app.dependency_overrides[deps.get_norm_repo] = lambda: _norm_repo_stub(
        norm_project_id
    )

    app.dependency_overrides[get_decision_norm_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


class TestDecisionNormsRoutes:
    """Тесты роутов DecisionNorm (связь Decision ↔ Norm)."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный DecisionNormService."""
        service = AsyncMock()
        service.link = AsyncMock()
        service.unlink = AsyncMock()
        service.list_norms_by_decision = AsyncMock()
        service.list_decisions_by_norm = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_service):
        """AsyncClient с живым гвардом и моками сервисов."""
        app = _app(service=mock_service)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        app.dependency_overrides.clear()

    async def test_link_decision_norm(self, client, mock_service):
        """POST /api/decisions/{id}/norms/{norm_id} — 204."""
        response = await client.post(
            f"/api/decisions/{uuid4()}/norms/{uuid4()}"
        )

        assert response.status_code == 204
        mock_service.link.assert_called_once()

    async def test_link_value_error(self, client, mock_service):
        """POST: разные проекты — ValueError — 400, не 500."""
        mock_service.link.side_effect = ValueError(
            "Нельзя связать решение и норму из разных проектов"
        )

        response = await client.post(
            f"/api/decisions/{uuid4()}/norms/{uuid4()}"
        )

        assert response.status_code == 400
        assert "разных проектов" in response.json()["detail"]

    async def test_unlink_decision_norm(self, client, mock_service):
        """DELETE /api/decisions/{id}/norms/{norm_id} — 204."""
        response = await client.delete(
            f"/api/decisions/{uuid4()}/norms/{uuid4()}"
        )

        assert response.status_code == 204
        mock_service.unlink.assert_called_once()

    async def test_list_norms_by_decision(self, client, mock_service):
        """GET /api/decisions/{id}/norms — 200, массив UUID-строк."""
        norm_ids = [uuid4(), uuid4()]
        mock_service.list_norms_by_decision.return_value = norm_ids

        response = await client.get(f"/api/decisions/{uuid4()}/norms")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0] == str(norm_ids[0])

    async def test_list_decisions_by_norm(self, client, mock_service):
        """GET /api/norms/{id}/decisions — 200, массив UUID-строк."""
        decision_ids = [uuid4()]
        mock_service.list_decisions_by_norm.return_value = decision_ids

        response = await client.get(f"/api/norms/{uuid4()}/decisions")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert data[0] == str(decision_ids[0])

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
        router_guards = {item.dependency for item in decision_norms_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер связей «решение ↔ норма» потерял гвард изоляции: "
            "изоляционные кейсы модуля перестанут что-либо доказывать"
        )

    async def test_foreign_decision_norms_404(self, mock_service):
        """Чужое решение: связь, разрыв и список норм — 404 с телом гварда.

        Сервис-мок отвечает успехом, поэтому при снятой защите кейс получает
        204/200 и падает — он измеряет именно отказ гварда.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        decision_id = uuid4()
        norm_id = uuid4()
        mock_service.list_norms_by_decision.return_value = [norm_id]
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            decision_project_id=uuid4(),
            norm_project_id=own_project_id,
        )

        for method, suffix, body, _ in DECISION_NORM_OPERATIONS:
            path = f"/api/decisions/{decision_id}/norms" + suffix.format(
                norm_id=norm_id
            )
            response = await _request(app, method, path, body)
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize(
        "method,suffix,body,expected", DECISION_NORM_OPERATIONS
    )
    async def test_member_decision_norms_allowed(
        self, method, suffix, body, expected, mock_service
    ):
        """Парный кейс: участник проходит те же операции над своим решением."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        decision_id = uuid4()
        norm_id = uuid4()
        mock_service.list_norms_by_decision.return_value = [norm_id]
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            decision_project_id=project_id,
            norm_project_id=project_id,
        )

        path = f"/api/decisions/{decision_id}/norms" + suffix.format(
            norm_id=norm_id
        )
        response = await _request(app, method, path, body)

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_norm_decisions_404(self, mock_service):
        """Решения чужой нормы — 404 от гварда (ветка `norm_id`)."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        norm_id = uuid4()
        mock_service.list_decisions_by_norm.return_value = [uuid4()]
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            norm_project_id=uuid4(),
        )

        for method, suffix, body, _ in DECISIONS_BY_NORM_OPERATIONS:
            response = await _request(
                app, method, f"/api/norms/{norm_id}/decisions{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize(
        "method,suffix,body,expected", DECISIONS_BY_NORM_OPERATIONS
    )
    async def test_member_norm_decisions_allowed(
        self, method, suffix, body, expected, mock_service
    ):
        """Парный кейс: решения своей нормы доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        norm_id = uuid4()
        mock_service.list_decisions_by_norm.return_value = []
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            norm_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/norms/{norm_id}/decisions{suffix}", body
        )

        assert response.status_code == expected, (method, response.text)
