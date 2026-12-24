"""Тесты роутов Norm (11 тестов).

httpx.AsyncClient + ASGITransport, отдельный FastAPI app,
мок сервиса через dependency_overrides.

Долг №1, батч 3 (ветка `fix/gip-isolation-batch3`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены обе ветки гварда, которые
встречаются в маршрутах модуля: `project_id` (список/создание нормы проекта)
и `norm_id` (норма по id, правка, удаление). Отказ изоляции проверяется
парными кейсами («участник → 200/201/204» и «чужой → 404 с телом
`NOT_FOUND_DETAIL`»), плюс мета-тест «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту, а не форму ответа: при
снятой проверке (мутации M1/M2 в записке `_analysis/gip_debt1_batch3.md`)
негативные кейсы получают 200/201/204 и падают. Для этого фейки
репозиториев отдают **существующие** строки: единственный источник 404 в
негативном кейсе — решение политики доступа, а не «объекта нет».
"""

from datetime import UTC, date, datetime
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
    get_norm_service,
)
from backend.src.adapters.api.routes.norms import router as norms_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    NormType,
    ProjectMemberRole,
    UserRole,
)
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

#: (метод, JSON-тело, ожидаемый код для участника) — операции над нормой
#: (ветка гварда `norm_id`).
NORM_OPERATIONS = [
    ("GET", None, 200),
    ("PATCH", {"code": "СНиП 1.0"}, 200),
    ("DELETE", None, 204),
]

#: Те же операции в разрезе проекта (ветка гварда `project_id`).
PROJECT_NORM_OPERATIONS = [
    ("GET", None, 200),
    ("POST", {"code": "ГОСТ Р 21.101-2026", "title": "Т", "norm_type": "gost"}, 201),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_norm(
    id: UUID = None,
    project_id: UUID = None,
    code: str = "ГОСТ Р 21.101-2026",
):
    """Мок доменной сущности Norm (dataclass-like)."""
    norm = AsyncMock()
    norm.id = id or uuid4()
    norm.project_id = project_id or uuid4()
    norm.code = code
    norm.title = "Основные положения"
    norm.norm_type = NormType.GOST
    norm.issued_at = date(2026, 1, 1)
    norm.source_url = "https://gost.ru"
    norm.document_id = None
    norm.created_at = datetime.now(UTC)
    norm.updated_at = datetime.now(UTC)
    return norm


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


def _norm_repo_stub(norm=None) -> AsyncMock:
    """Репозиторий нормы для гварда: читается `get_by_id` (ветка `norm_id`).

    `norm` задан — гвард видит ровно эту норму (так проверяется отказ по её
    проекту); иначе норма «существует» с запрошенным id — бизнес-кейсы модуля
    проверяют сервис, а не отсутствие строки.
    """
    if norm is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=norm))

    async def _get_by_id(norm_id):
        return _make_norm(id=norm_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    norm=None,
) -> FastAPI:
    """Приложение из роутера норм с живым гвардом."""
    app = FastAPI()
    app.include_router(norms_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_norm_repo] = lambda: _norm_repo_stub(norm)

    app.dependency_overrides[get_norm_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _norm_body() -> dict:
    return {"code": "ГОСТ Р 21.101-2026", "title": "Т", "norm_type": "gost"}


class TestNormsRoutes:
    """Тесты роутов Norm."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный NormService."""
        service = AsyncMock()
        service.get = AsyncMock()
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

    async def test_list_norms(self, client, mock_service):
        """GET /api/projects/{id}/norms — 200, список."""
        project_id = uuid4()
        mock_service.list_by_project.return_value = [_make_norm()]

        response = await client.get(f"/api/projects/{project_id}/norms")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["code"] == "ГОСТ Р 21.101-2026"

    async def test_create_norm(self, client, mock_service):
        """POST /api/projects/{id}/norms — 201."""
        project_id = uuid4()
        created = _make_norm(project_id=project_id)
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/norms",
            json={
                "code": "ГОСТ Р 21.101-2026",
                "title": "Основные положения",
                "norm_type": "gost",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["code"] == "ГОСТ Р 21.101-2026"
        assert data["norm_type"] == "gost"

    async def test_create_norm_duplicate_code(self, client, mock_service):
        """POST: дубль code — ValueError из сервиса — 400, не 500."""
        project_id = uuid4()
        mock_service.create.side_effect = ValueError(
            "Норма с обозначением ГОСТ Р 21.101-2026 уже существует в проекте"
        )

        response = await client.post(
            f"/api/projects/{project_id}/norms",
            json={
                "code": "ГОСТ Р 21.101-2026",
                "title": "Основные положения",
                "norm_type": "gost",
            },
        )

        assert response.status_code == 400
        assert "уже существует" in response.json()["detail"]

    async def test_get_norm_not_found(self, client, mock_service):
        """GET /api/norms/{id} — 404."""
        mock_service.get.return_value = None

        response = await client.get(f"/api/norms/{uuid4()}")

        assert response.status_code == 404

    async def test_update_norm(self, client, mock_service):
        """PATCH /api/norms/{id} — 200."""
        norm_id = uuid4()
        updated = _make_norm(id=norm_id, code="СНиП 1.0")
        mock_service.update.return_value = updated

        response = await client.patch(
            f"/api/norms/{norm_id}",
            json={"code": "СНиП 1.0"},
        )

        assert response.status_code == 200
        assert response.json()["code"] == "СНиП 1.0"

    async def test_delete_norm(self, client, mock_service):
        """DELETE /api/norms/{id} — 204."""
        response = await client.delete(f"/api/norms/{uuid4()}")

        assert response.status_code == 204

    # ============================================================
    # Изоляция норм по членству (долг №1, батч 3)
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
        router_guards = {item.dependency for item in norms_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер норм потерял гвард изоляции: изоляционные кейсы модуля "
            "перестанут что-либо доказывать"
        )

    async def test_foreign_norm_404(self, mock_service):
        """Чужая норма не видна, не правится и не удаляется: 404 гварда.

        Сервис-мок отдаёт «найденную» норму, поэтому при снятой защите кейс
        получает 200/204 и падает — он измеряет именно отказ гварда, а не
        отсутствие строки.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        norm = _make_norm(project_id=uuid4())
        mock_service.get.return_value = norm
        mock_service.update.return_value = norm
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            norm=norm,
        )

        for method, body, _ in NORM_OPERATIONS:
            response = await _request(app, method, f"/api/norms/{norm.id}", body)
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", NORM_OPERATIONS)
    async def test_member_norm_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: участник проекта проходит те же операции над нормой."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        norm = _make_norm(project_id=project_id)
        mock_service.get.return_value = norm
        mock_service.update.return_value = norm
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=project_id,
            norm=norm,
        )

        response = await _request(app, method, f"/api/norms/{norm.id}", body)

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_norms_404(self, mock_service):
        """Список и создание норм чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_norm(
            project_id=foreign_project_id
        )
        app = _app(service=mock_service, actor=actor, member_scope=own_project_id)

        for method, body, _ in PROJECT_NORM_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/projects/{foreign_project_id}/norms",
                body or _norm_body(),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", PROJECT_NORM_OPERATIONS)
    async def test_member_project_norms_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: нормы своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_norm(project_id=project_id)
        app = _app(service=mock_service, actor=actor, member_scope=project_id)

        response = await _request(
            app,
            method,
            f"/api/projects/{project_id}/norms",
            body or _norm_body(),
        )

        assert response.status_code == expected, (method, response.text)
