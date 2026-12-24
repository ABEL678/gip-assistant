"""Тесты роутов Result (12 тестов).

Используем httpx.AsyncClient + ASGITransport.

Долг №1, батч 3 (ветка `fix/gip-isolation-batch3`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены обе ветки гварда, которые
встречаются в маршрутах модуля: `project_id` (список/создание результата
проекта) и `result_id` (результат по id, правка, удаление). Отказ изоляции
проверяется парными кейсами («участник → 200/201/204» и «чужой → 404 с телом
`NOT_FOUND_DETAIL`»), плюс мета-тест «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки репозиториев отдают
**существующие** строки, поэтому единственный источник 404 в негативном кейсе
— решение политики доступа, а не «объекта нет» (мутации M1/M2 в записке
`_analysis/gip_debt1_batch3.md`).
"""

from datetime import UTC, datetime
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
    get_result_service,
)
from backend.src.adapters.api.routes.results import router as results_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]` пропускает его и на чтение, и на запись,
# поэтому 404 в негативном кейсе приходит именно от гварда изоляции, а не от
# ролевого гейта.
ACTOR_ROLE = UserRole.GIP

#: «Членство в любом проекте» — фейк для бизнес-кейсов модуля: они проверяют
#: форму ответа, а не изоляцию. Изоляционные кейсы обязаны передавать
#: конкретный id проекта, иначе негатив ничего не доказывает.
_PERMISSIVE = object()

#: (метод, JSON-тело, ожидаемый код для участника) — операции над результатом
#: (ветка гварда `result_id`).
RESULT_OPERATIONS = [
    ("GET", None, 200),
    ("PATCH", {"formulation": "Обновлённый результат"}, 200),
    ("DELETE", None, 204),
]

#: Те же операции в разрезе проекта (ветка гварда `project_id`).
PROJECT_RESULT_OPERATIONS = [
    ("GET", None, 200),
    ("POST", {"formulation": "Новый результат", "source": "test"}, 201),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_result(
    id: UUID = None,
    project_id: UUID = None,
    formulation: str = "Результат",
    source: str = "test",
    approved_by: UUID = None,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок result."""
    result = AsyncMock()
    result.id = id or uuid4()
    result.project_id = project_id or uuid4()
    result.formulation = formulation
    result.source = source
    result.approved_by = approved_by
    result.created_at = created_at or datetime.now(UTC)
    result.updated_at = updated_at or datetime.now(UTC)
    return result


def _project_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует."""

    async def _get_by_id(project_id):
        return Project(
            id=project_id,
            name="P",
            code="P",
            owner_user_id=uuid4(),
            organization_id=DEFAULT_ORG,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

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


def _result_repo_stub(result=None) -> AsyncMock:
    """Репозиторий результата для гварда: читается `get_by_id` (`result_id`).

    `result` задан — гвард видит ровно этот результат (так проверяется отказ
    по его проекту); иначе результат «существует» с запрошенным id —
    бизнес-кейсы модуля проверяют сервис, а не отсутствие строки.
    """
    if result is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=result))

    async def _get_by_id(result_id):
        return _make_result(id=result_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    result=None,
) -> FastAPI:
    """Приложение из роутера результатов с живым гвардом."""
    app = FastAPI()
    app.include_router(results_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_result_repo] = lambda: _result_repo_stub(
        result
    )

    app.dependency_overrides[get_result_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _result_body() -> dict:
    return {"formulation": "Новый результат", "source": "test"}


class TestResultsRoutes:
    """Тесты роутов Result."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный ResultService."""
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_project = AsyncMock()
        service.create = AsyncMock()
        service.update = AsyncMock()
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

    async def test_list_results(self, client, mock_service):
        """GET /api/projects/{id}/results — список."""
        project_id = uuid4()
        result_obj = _make_result(id=uuid4(), formulation="Результат 1")
        mock_service.list_by_project.return_value = [result_obj]

        response = await client.get(f"/api/projects/{project_id}/results")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["formulation"] == "Результат 1"

    async def test_create_result(self, client, mock_service):
        """POST /api/projects/{id}/results — 201."""
        project_id = uuid4()
        created = _make_result(id=uuid4(), formulation="Новый результат")
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/results",
            json={"formulation": "Новый результат", "source": "test"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Новый результат"
        assert "id" in data

    async def test_get_result_by_id(self, client, mock_service):
        """GET /api/results/{id} — 200."""
        result_id = uuid4()
        result_obj = _make_result(id=result_id, formulation="Результат по ID")
        mock_service.get_by_id.return_value = result_obj

        response = await client.get(f"/api/results/{result_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(result_id)

    async def test_get_result_not_found(self, client, mock_service):
        """GET /api/results/{nonexistent} — 404."""
        result_id = uuid4()
        mock_service.get_by_id.return_value = None

        response = await client.get(f"/api/results/{result_id}")

        assert response.status_code == 404

    async def test_update_result(self, client, mock_service):
        """PATCH /api/results/{id} — 200."""
        result_id = uuid4()
        updated = _make_result(
            id=result_id,
            formulation="Обновлённый результат",
            source="updated",
        )
        mock_service.update.return_value = updated

        response = await client.patch(
            f"/api/results/{result_id}",
            json={"formulation": "Обновлённый результат", "source": "updated"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["formulation"] == "Обновлённый результат"

    async def test_delete_result(self, client, mock_service):
        """DELETE /api/results/{id} — 204."""
        result_id = uuid4()

        response = await client.delete(f"/api/results/{result_id}")

        assert response.status_code == 204

    async def test_create_result_empty_formulation(self, client, mock_service):
        """POST с пустой formulation — 422."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/results",
            json={"formulation": ""},
        )

        assert response.status_code == 422

    # ============================================================
    # Изоляция результатов по членству (долг №1, батч 3)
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
        router_guards = {item.dependency for item in results_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер результатов потерял гвард изоляции: изоляционные кейсы "
            "модуля перестанут что-либо доказывать"
        )

    async def test_foreign_result_404(self, mock_service):
        """Чужой результат не виден, не правится и не удаляется: 404 гварда.

        Сервис-мок отдаёт «найденный» результат, поэтому при снятой защите
        кейс получает 200/204 и падает — он измеряет именно отказ гварда, а не
        отсутствие строки.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        result = _make_result(project_id=uuid4())
        mock_service.get_by_id.return_value = result
        mock_service.update.return_value = result
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            result=result,
        )

        for method, body, _ in RESULT_OPERATIONS:
            response = await _request(
                app, method, f"/api/results/{result.id}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", RESULT_OPERATIONS)
    async def test_member_result_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: участник проекта проходит те же операции."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        result = _make_result(project_id=project_id)
        mock_service.get_by_id.return_value = result
        mock_service.update.return_value = result
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            result=result,
        )

        response = await _request(app, method, f"/api/results/{result.id}", body)

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_results_404(self, mock_service):
        """Список и создание результатов чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_result(
            project_id=foreign_project_id
        )
        app = _app(service=mock_service, actor=actor, member_scope=own_project_id)

        for method, body, _ in PROJECT_RESULT_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/projects/{foreign_project_id}/results",
                body or _result_body(),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", PROJECT_RESULT_OPERATIONS)
    async def test_member_project_results_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: результаты своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_result(project_id=project_id)
        app = _app(service=mock_service, actor=actor, member_scope=project_id)

        response = await _request(
            app,
            method,
            f"/api/projects/{project_id}/results",
            body or _result_body(),
        )

        assert response.status_code == expected, (method, response.text)
