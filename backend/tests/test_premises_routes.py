"""Тесты роутов Premise (7 тестов).

Используем httpx.AsyncClient + AsyncFixtures для обхода проблемы
FastAPI 0.143.x + TestClient (middleware не инициализирует AsyncExitStack).

Пилот долга №1: гвард (`enforce_ownership`) здесь **живой**, общего хелпера
`apply_auth_overrides` в модуле нет. Подменены только актор, сессия и
репозитории, которые читает гвард; решение о доступе принимает доменная
политика (`domain/services/project_access.py`). Кейсы ниже проверяют три
ветки гварда: `project_id` (список/создание), `premise_id` (GET/PATCH/DELETE)
и их парность «участник → 200 / чужой → 404».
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
    get_premise_service,
    get_storage_port,
)
from backend.src.adapters.api.routes.premises import router as premises_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    ProjectMemberRole,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]`, поэтому с ролью ниже ГИП парный
# положительный кейс ловил бы 403 от ролевого гейта, а негативный — 403
# вместо 404 от гварда (риск 6 отчёта по инвентаризации).
ACTOR_ROLE = UserRole.GIP

#: (метод, суффикс пути, JSON-тело, ожидаемый код для участника) — операции
#: над вводной (ветка гварда `premise_id`).
PREMISE_OPERATIONS = [
    ("GET", "", None, 200),
    ("PATCH", "", {"name": "Обновлённая вводная", "category": "tz"}, 200),
    ("DELETE", "", None, 204),
]

#: Те же операции над вводной проекта (ветка гварда `project_id`).
PROJECT_PREMISE_OPERATIONS = [
    ("GET", "", None, 200),
    (
        "POST",
        "",
        {
            "category": "contract",
            "name": "Новая вводная",
            "source": "test",
            "date": None,
            "actual": True,
            "mandatory": True,
        },
        201,
    ),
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


def _member_repo_stub(member_project_id: UUID | None) -> AsyncMock:
    """Членство только в проекте `member_project_id`.

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект (мутация M3), обязан ронять негативные
    кейсы. `None` — «членства нет нигде».
    """

    async def _get_by_project_and_user(project_id, user_id):
        if member_project_id is not None and project_id == member_project_id:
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
    """Репозиторий вводной для гварда.

    `premise` задан — гвард видит ровно эту вводную (так проверяется отказ по
    её проекту); иначе вводная «существует» с запрошенным id — бизнес-кейсы
    модуля проверяют сервис, а не отсутствие строки.
    """
    if premise is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=premise))

    async def _get_by_id(premise_id):
        return _make_premise(id=premise_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    mock_service,
    fake_storage,
    *,
    actor: User = TEST_USER,
    member_project_id: UUID | None = None,
    premise=None,
) -> FastAPI:
    """Приложение из роутера вводных с живым гвардом и моками сервиса/хранилища."""
    app = FastAPI()
    app.include_router(premises_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_project_id)
    )
    app.dependency_overrides[deps.get_premise_repo] = lambda: _premise_repo_stub(
        premise
    )

    app.dependency_overrides[get_premise_service] = lambda: mock_service
    app.dependency_overrides[get_storage_port] = lambda: fake_storage
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _make_premise(
    id: UUID = None,
    project_id: UUID = None,
    category: PremiseCategory = PremiseCategory.CONTRACT,
    name: str = "Договор",
    source: str = "test",
    date_val: date = None,
    actual: bool = True,
    mandatory: bool = True,
    link: str = None,
    valid_until: date = None,
    data: dict = None,
    schema: dict = None,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок premise dataclass-like object."""
    premise = AsyncMock()
    premise.id = id or uuid4()
    premise.project_id = project_id or uuid4()
    premise.category = category
    premise.name = name
    premise.source = source
    premise.date = date_val
    premise.actual = actual
    premise.mandatory = mandatory
    premise.link = link
    premise.valid_until = valid_until
    premise.data = data or {}
    premise.schema = schema or {}
    premise.source_goal_id = None
    premise.source_document_id = None
    premise.created_at = created_at or datetime.now(UTC)
    premise.updated_at = updated_at or datetime.now(UTC)
    return premise


class TestPremisesRoutes:
    """Тесты роутов Premise."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный PremiseService."""
        service = AsyncMock()
        service.get = AsyncMock()
        service.list_by_project = AsyncMock()
        service.create = AsyncMock()
        service.update = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_service, fake_storage):
        """Создаём AsyncClient с моками зависимостей."""
        app = _app(mock_service, fake_storage)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        # Очистка
        app.dependency_overrides.clear()

    async def test_get_premises_list(self, client, mock_service):
        """GET /api/projects/{id}/premises — список."""
        project_id = uuid4()
        premise_obj = _make_premise(
            id=uuid4(),
            name="Договор",
            category=PremiseCategory.CONTRACT,
        )
        mock_service.list_by_project.return_value = [premise_obj]

        response = await client.get(f"/api/projects/{project_id}/premises")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["name"] == "Договор"

    async def test_create_premise(self, client, mock_service):
        """POST /api/projects/{id}/premises — 201, создаёт."""
        project_id = uuid4()
        created_premise = _make_premise(
            id=uuid4(),
            name="Новая вводная",
            category=PremiseCategory.CONTRACT,
        )
        mock_service.create.return_value = created_premise

        response = await client.post(
            f"/api/projects/{project_id}/premises",
            json={
                "category": "contract",
                "name": "Новая вводная",
                "source": "test",
                "date": None,
                "actual": True,
                "mandatory": True,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Новая вводная"
        assert "id" in data

    async def test_get_premise_by_id(self, client, mock_service):
        """GET /api/premises/{id} — 200."""
        premise_id = uuid4()
        premise_obj = _make_premise(id=premise_id, name="Договор")
        mock_service.get.return_value = premise_obj

        response = await client.get(f"/api/premises/{premise_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(premise_id)

    async def test_get_premise_not_found(self, client, mock_service):
        """GET /api/premises/{nonexistent} — 404."""
        premise_id = uuid4()
        mock_service.get.return_value = None

        response = await client.get(f"/api/premises/{premise_id}")

        assert response.status_code == 404

    async def test_update_premise(self, client, mock_service):
        """PATCH /api/premises/{id} — 200, обновляет."""
        premise_id = uuid4()
        updated_premise = _make_premise(
            id=premise_id,
            name="Обновлённая вводная",
            category=PremiseCategory.TZ,
        )
        mock_service.update.return_value = updated_premise

        response = await client.patch(
            f"/api/premises/{premise_id}",
            json={"name": "Обновлённая вводная", "category": "tz"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Обновлённая вводная"

    async def test_delete_premise(self, client, mock_service):
        """DELETE /api/premises/{id} — 204."""
        premise_id = uuid4()

        response = await client.delete(f"/api/premises/{premise_id}")

        assert response.status_code == 204

    async def test_create_premise_invalid_data(self, client, mock_service):
        """POST с невалидными данными — 422 (Pydantic validation)."""
        project_id = uuid4()
        # category должен быть валидным enum значением
        response = await client.post(
            f"/api/projects/{project_id}/premises",
            json={
                "category": "invalid_category",  # невалидный enum
                "name": "Test",
                "source": "test",
                "date": None,
                "actual": True,
                "mandatory": True,
            },
        )

        # Pydantic вернёт 422 для невалидного enum
        assert response.status_code == 422

    async def test_create_premise_with_date(self, client, mock_service):
        """POST с датой — 201, ISO формат."""
        project_id = uuid4()
        created_premise = _make_premise(
            id=uuid4(),
            name="Вводная с датой",
            category=PremiseCategory.CONTRACT,
            date_val=date(2026, 10, 17),
        )
        mock_service.create.return_value = created_premise

        response = await client.post(
            f"/api/projects/{project_id}/premises",
            json={
                "category": "contract",
                "name": "Вводная с датой",
                "date": "2026-10-17",
                "valid_until": "2027-01-01",
                "actual": True,
                "mandatory": True,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Вводная с датой"
        assert data["date"] == "2026-10-17"

    # ---------- Файлы-исходники через StoragePort (N2) ----------

    async def test_upload_premise_file_uses_storage(
        self, client, mock_service, fake_storage
    ):
        """POST upload: байты уходят в StoragePort, в БД — ключ, не путь."""
        project_id = uuid4()
        mock_service.create.return_value = _make_premise(
            project_id=project_id,
            data={"storage_key": "premises/x"},
        )

        response = await client.post(
            f"/api/projects/{project_id}/premises/upload",
            files={"file": ("tz.txt", b"hello", "text/plain")},
        )

        assert response.status_code == 201
        assert len(fake_storage.saved) == 1
        key, content, content_type = fake_storage.saved[0]
        assert key.startswith(f"premises/{project_id}/")
        assert content == b"hello"
        assert content_type == "text/plain"

        data_arg = mock_service.create.call_args.kwargs["data"]
        assert data_arg["storage_key"] == key
        assert data_arg["file_name"] == "tz.txt"
        assert data_arg["file_size"] == 5
        assert "file_path" not in data_arg

    async def test_upload_premise_file_sanitizes_filename(
        self, client, mock_service, fake_storage
    ):
        """Имя файла не даёт выйти за пределы префикса ключа."""
        project_id = uuid4()
        mock_service.create.return_value = _make_premise(data={"storage_key": "k"})

        response = await client.post(
            f"/api/projects/{project_id}/premises/upload",
            files={"file": ("../evil.txt", b"x", "text/plain")},
        )

        assert response.status_code == 201
        key = fake_storage.saved[0][0]
        assert key.startswith(f"premises/{project_id}/")
        assert "../" not in key
        assert key.endswith("_evil.txt")

    async def test_upload_premise_file_removes_object_on_error(
        self, client, mock_service, fake_storage
    ):
        """Ошибка сохранения метаданных не оставляет осиротевший объект."""
        mock_service.create.side_effect = ValueError("bad premise")

        response = await client.post(
            f"/api/projects/{uuid4()}/premises/upload",
            files={"file": ("tz.txt", b"hello", "text/plain")},
        )

        assert response.status_code == 400
        assert len(fake_storage.saved) == 1
        assert fake_storage.deleted == [fake_storage.saved[0][0]]
        assert fake_storage.objects == {}

    async def test_download_premise_file_streams_from_storage(
        self, client, mock_service, fake_storage
    ):
        """GET file: байты идут из StoragePort потоком, не JSON."""
        key = "premises/p/file.txt"
        await fake_storage.save(key, b"hello", "text/plain")
        premise = _make_premise(
            data={
                "storage_key": key,
                "file_name": "file.txt",
                "mime_type": "text/plain",
            }
        )
        mock_service.get.return_value = premise

        response = await client.get(f"/api/premises/{premise.id}/file")

        assert response.status_code == 200
        assert response.content == b"hello"
        assert response.headers["content-type"].startswith("text/plain")
        assert "attachment" in response.headers["content-disposition"]
        assert fake_storage.opened == [key]

    async def test_download_premise_file_legacy_file_path(
        self, client, mock_service, fake_storage
    ):
        """Легаси-строки с data.file_path читаются через StoragePort."""
        legacy_path = "/old/uploads/tz.txt"
        await fake_storage.save(legacy_path, b"old", None)
        premise = _make_premise(
            data={"file_path": legacy_path, "file_name": "tz.txt"}
        )
        mock_service.get.return_value = premise

        response = await client.get(f"/api/premises/{premise.id}/file")

        assert response.status_code == 200
        assert response.content == b"old"
        assert fake_storage.opened == [legacy_path]

    async def test_download_premise_file_missing_object(
        self, client, mock_service
    ):
        """Объекта по ключу нет — 404, не 500."""
        premise = _make_premise(data={"storage_key": "missing/key"})
        mock_service.get.return_value = premise

        response = await client.get(f"/api/premises/{premise.id}/file")

        assert response.status_code == 404

    async def test_download_premise_file_without_key(self, client, mock_service):
        """Нет ни storage_key, ни file_path — 404."""
        premise = _make_premise(data={})
        mock_service.get.return_value = premise

        response = await client.get(f"/api/premises/{premise.id}/file")

        assert response.status_code == 404

    # ---------- Изоляция вводной по членству (пилот долга №1) ----------

    def test_guard_is_not_stubbed(self, mock_service, fake_storage):
        """Защита от повторной тихой заглушки гварда (долг №1, п.4).

        Кейс падает, если кто-то снова наденет общий хелпер-заглушку или
        снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
        докажут.
        """
        app = _app(mock_service, fake_storage)

        assert enforce_ownership not in app.dependency_overrides
        assert require_permission not in app.dependency_overrides
        router_guards = {item.dependency for item in premises_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер вводных потерял гвард изоляции: изоляционные кейсы модуля "
            "перестанут что-либо доказывать"
        )

    async def test_foreign_project_premise_404(
        self, mock_service, fake_storage
    ):
        """Чужая вводная не видна и не меняется: 404 с телом гварда.

        Сервис-мок отдаёт «найденную» вводную, поэтому при снятой или
        подменённой защите кейс получает 200/204 и падает — он измеряет
        именно отказ гварда (мутации M1–M3).
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        premise = _make_premise(project_id=foreign_project_id)
        mock_service.get.return_value = premise
        mock_service.update.return_value = premise
        app = _app(
            mock_service,
            fake_storage,
            actor=actor,
            member_project_id=own_project_id,
            premise=premise,
        )

        for method, suffix, body, _ in PREMISE_OPERATIONS:
            response = await _request(
                app, method, f"/api/premises/{premise.id}{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", PREMISE_OPERATIONS)
    async def test_member_premise_operations_allowed(
        self, method, suffix, body, expected, mock_service, fake_storage
    ):
        """Парный кейс: участник проекта проходит те же операции."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        premise = _make_premise(project_id=project_id)
        mock_service.get.return_value = premise
        mock_service.update.return_value = premise
        app = _app(
            mock_service,
            fake_storage,
            actor=actor,
            member_project_id=project_id,
            premise=premise,
        )

        response = await _request(
            app, method, f"/api/premises/{premise.id}{suffix}", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_premises_list_and_create_404(
        self, mock_service, fake_storage
    ):
        """Список и создание вводных чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_premise(
            project_id=foreign_project_id
        )
        app = _app(
            mock_service,
            fake_storage,
            actor=actor,
            member_project_id=own_project_id,
        )

        for method, suffix, body, _ in PROJECT_PREMISE_OPERATIONS:
            response = await _request(
                app, method, f"/api/projects/{foreign_project_id}/premises{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", PROJECT_PREMISE_OPERATIONS)
    async def test_member_project_premises_list_and_create_allowed(
        self, method, suffix, body, expected, mock_service, fake_storage
    ):
        """Парный кейс: вводные своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_premise(project_id=project_id)
        app = _app(
            mock_service,
            fake_storage,
            actor=actor,
            member_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/projects/{project_id}/premises", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_admin_reads_foreign_premise(
        self, mock_service, fake_storage
    ):
        """Администратор видит чужую вводную без членства (исключение политики)."""
        admin = User(id=uuid4(), name="admin", role=UserRole.ADMIN)
        premise = _make_premise(project_id=uuid4())
        mock_service.get.return_value = premise
        app = _app(mock_service, fake_storage, actor=admin, premise=premise)

        response = await _request(app, "GET", f"/api/premises/{premise.id}")

        assert response.status_code == 200, response.text
