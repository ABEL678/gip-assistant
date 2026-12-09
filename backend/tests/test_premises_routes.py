"""Тесты роутов Premise (7 тестов).

Используем httpx.AsyncClient + AsyncFixtures для обхода проблемы
FastAPI 0.143.x + TestClient (middleware не инициализирует AsyncExitStack).
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.domain.value_objects.enums import PremiseCategory
from backend.tests.auth_test_utils import apply_auth_overrides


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
        # Создаём тестовый FastAPI app
        from backend.src.adapters.api.dependencies import (
            get_premise_service,
            get_storage_port,
        )
        from backend.src.adapters.api.routes.premises import router as premises_router

        app = FastAPI()
        app.include_router(premises_router)
        apply_auth_overrides(app)

        # Мокируем зависимости: сервис — AsyncMock, хранилище — in-memory fake
        def override_get_service():
            return mock_service

        app.dependency_overrides[get_premise_service] = override_get_service
        app.dependency_overrides[get_storage_port] = lambda: fake_storage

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

