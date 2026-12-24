"""Тесты роутов ProjectStandard (14 тестов).

Используем httpx.AsyncClient + ASGITransport.

Долг №1, батч 4 (ветка `fix/gip-isolation-batch4`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены обе ветки гварда, которые
встречаются в маршрутах модуля: `premise_id` (список и создание стандарта
вводной) и `standard_id` (стандарт по id, правка, удаление — гвард идёт по
цепочке стандарт → вводная → проект). Отказ изоляции проверяется парными
кейсами («участник → 200/201/204» и «чужой → 404 с телом `NOT_FOUND_DETAIL`»),
плюс мета-тест «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки репозиториев отдают
**существующие** строки (стандарт и его вводная на месте), поэтому
единственный источник 404 в негативном кейсе — решение политики доступа, а не
«объекта нет» (мутации M1/M2 в записке `_analysis/gip_debt1_batch4.md`).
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
    get_project_standard_service,
)
from backend.src.adapters.api.routes.project_standards import (
    router as project_standards_router,
)
from backend.src.domain.entities.premise import Premise
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.project_standard import ProjectStandard
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    ProjectMemberRole,
    ProjectStandardType,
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

#: (метод, JSON-тело, ожидаемый код для участника) — операции над стандартом
#: (ветка гварда `standard_id`).
STANDARD_OPERATIONS = [
    ("GET", None, 200),
    ("PATCH", {"type": "format", "value": {"new": "value"}}, 200),
    ("DELETE", None, 204),
]

#: Те же операции в разрезе вводной (ветка гварда `premise_id`).
PREMISE_STANDARD_OPERATIONS = [
    ("GET", None, 200),
    ("POST", {"type": "composition", "value": {"key": "value"}}, 201),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_standard(
    id: UUID = None,
    premise_id: UUID = None,
    type: ProjectStandardType = ProjectStandardType.DEADLINE,
    value: dict = None,
    approved_by: UUID = None,
    created_at: datetime = None,
    updated_at: datetime = None,
) -> ProjectStandard:
    """Стандарт как доменная сущность: роут читает её через `from_attributes`."""
    return ProjectStandard(
        premise_id=premise_id or uuid4(),
        type=type,
        value=value or {},
        approved_by=approved_by,
        id=id or uuid4(),
        created_at=created_at or datetime.now(UTC),
        updated_at=updated_at or datetime.now(UTC),
    )


def _make_premise(premise_id: UUID = None, project_id: UUID = None) -> Premise:
    """Вводная: гвард берёт проект стандарта из `premise.project_id`."""
    return Premise(
        project_id=project_id or uuid4(),
        category=PremiseCategory.CONTRACT,
        name="Договор",
        id=premise_id or uuid4(),
    )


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


def _premise_repo_stub(premise=None) -> AsyncMock:
    """Репозиторий вводной для гварда: читается `get_by_id` (`premise_id`).

    `premise` задан — гвард видит ровно эту вводную (так проверяется отказ по
    её проекту); иначе вводная «существует» с запрошенным id — бизнес-кейсы
    модуля проверяют сервис, а не отсутствие строки.
    """
    if premise is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=premise))

    async def _get_by_id(premise_id):
        return _make_premise(premise_id=premise_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _standard_repo_stub(standard=None) -> AsyncMock:
    """Репозиторий стандарта для гварда: читается `get_by_id` (`standard_id`)."""
    if standard is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=standard))

    async def _get_by_id(standard_id):
        return _make_standard(id=standard_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    premise=None,
    standard=None,
) -> FastAPI:
    """Приложение из роутера стандартов с живым гвардом."""
    app = FastAPI()
    app.include_router(project_standards_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_premise_repo] = lambda: (
        _premise_repo_stub(premise)
    )
    app.dependency_overrides[deps.get_project_standard_repo] = lambda: (
        _standard_repo_stub(standard)
    )

    app.dependency_overrides[get_project_standard_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _with_premise(body, premise_id):
    """Тело POST стандарта: `premise_id` берётся из пути, а не из литерала.

    Без этого позитивный кейс падал бы на валидации DTO (422), а не измерял
    доступ: `ProjectStandardCreate.premise_id` — обязательное поле.
    """
    if body is None:
        return None
    return {**body, "premise_id": str(premise_id)}


class TestProjectStandardsRoutes:
    """Тесты роутов ProjectStandard."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный ProjectStandardService."""
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_premise = AsyncMock()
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

    async def test_list_standards(self, client, mock_service):
        """GET /api/premises/{id}/standards — список."""
        premise_id = uuid4()
        standard_obj = _make_standard(
            id=uuid4(),
            type=ProjectStandardType.DEADLINE,
        )
        mock_service.list_by_premise.return_value = [standard_obj]

        response = await client.get(f"/api/premises/{premise_id}/standards")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["type"] == "deadline"

    async def test_create_standard(self, client, mock_service):
        """POST /api/premises/{id}/standards — 201."""
        premise_id = uuid4()
        created = _make_standard(
            id=uuid4(),
            type=ProjectStandardType.COMPOSITION,
            value={"key": "value"},
        )
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/premises/{premise_id}/standards",
            json={
                "premise_id": str(premise_id),
                "type": "composition",
                "value": {"key": "value"},
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["type"] == "composition"
        assert "id" in data

    async def test_get_standard_by_id(self, client, mock_service):
        """GET /api/standards/{id} — 200."""
        standard_id = uuid4()
        standard_obj = _make_standard(id=standard_id)
        mock_service.get_by_id.return_value = standard_obj

        response = await client.get(f"/api/standards/{standard_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(standard_id)

    async def test_get_standard_not_found(self, client, mock_service):
        """GET /api/standards/{nonexistent} — 404 сервиса, а не гварда.

        Гвард пропускает администратора (`TEST_USER`) и видит существующий
        стандарт, поэтому этот 404 — собственный ответ роута на `None` из
        сервиса; отказ изоляции проверяют изоляционные кейсы ниже.
        """
        standard_id = uuid4()
        mock_service.get_by_id.return_value = None

        response = await client.get(f"/api/standards/{standard_id}")

        assert response.status_code == 404
        assert response.json()["detail"] != NOT_FOUND_DETAIL

    async def test_update_standard(self, client, mock_service):
        """PATCH /api/standards/{id} — 200."""
        standard_id = uuid4()
        updated = _make_standard(
            id=standard_id,
            type=ProjectStandardType.FORMAT,
            value={"new": "value"},
        )
        mock_service.update.return_value = updated

        response = await client.patch(
            f"/api/standards/{standard_id}",
            json={"type": "format", "value": {"new": "value"}},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["type"] == "format"

    async def test_delete_standard(self, client, mock_service):
        """DELETE /api/standards/{id} — 204."""
        standard_id = uuid4()

        response = await client.delete(f"/api/standards/{standard_id}")

        assert response.status_code == 204

    async def test_create_standard_invalid_type(self, client, mock_service):
        """POST с невалидным type — 422."""
        premise_id = uuid4()

        response = await client.post(
            f"/api/premises/{premise_id}/standards",
            json={"type": "invalid_type", "value": {}},
        )

        assert response.status_code == 422

    # ============================================================
    # Изоляция стандартов по членству (долг №1, батч 4)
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
        router_guards = {
            item.dependency for item in project_standards_router.dependencies
        }
        assert enforce_ownership in router_guards, (
            "роутер стандартов потерял гвард изоляции: изоляционные кейсы "
            "модуля перестанут что-либо доказывать"
        )

    async def test_foreign_standard_404(self, mock_service):
        """Чужой стандарт не виден, не правится и не удаляется: 404 гварда.

        Цепочка гварда (стандарт → вводная → проект) полностью «существует»,
        а сервис-мок отдаёт успех правки/удаления, поэтому при снятой защите
        кейс получает 200/204 и падает — он измеряет именно отказ гварда.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        premise = _make_premise()
        standard = _make_standard(premise_id=premise.id)
        mock_service.get_by_id.return_value = standard
        mock_service.update.return_value = standard
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            premise=premise,
            standard=standard,
        )

        for method, body, _ in STANDARD_OPERATIONS:
            response = await _request(
                app, method, f"/api/standards/{standard.id}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", STANDARD_OPERATIONS)
    async def test_member_standard_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: участник проекта проходит те же операции."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        premise = _make_premise()
        standard = _make_standard(premise_id=premise.id)
        mock_service.get_by_id.return_value = standard
        mock_service.update.return_value = standard
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=premise.project_id,
            premise=premise,
            standard=standard,
        )

        response = await _request(
            app, method, f"/api/standards/{standard.id}", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_premise_standards_404(self, mock_service):
        """Список и создание стандартов чужой вводной — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        premise = _make_premise()
        mock_service.list_by_premise.return_value = []
        mock_service.create.return_value = _make_standard(premise_id=premise.id)
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            premise=premise,
        )

        for method, body, _ in PREMISE_STANDARD_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/premises/{premise.id}/standards",
                _with_premise(body, premise.id),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", PREMISE_STANDARD_OPERATIONS)
    async def test_member_premise_standards_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: стандарты своей вводной доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        premise = _make_premise()
        mock_service.list_by_premise.return_value = []
        mock_service.create.return_value = _make_standard(premise_id=premise.id)
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=premise.project_id,
            premise=premise,
        )

        response = await _request(
            app,
            method,
            f"/api/premises/{premise.id}/standards",
            _with_premise(body, premise.id),
        )

        assert response.status_code == expected, (method, response.text)
