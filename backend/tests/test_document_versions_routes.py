"""Тесты роутов версий ГОСТ-документа (M4: байты — через хранилище).

httpx.AsyncClient + ASGITransport + отдельный FastAPI app + dependency_overrides
(правило AGENTS.md: TestClient с FastAPI 0.143.x не используется).
"""

import hashlib
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.dependencies import get_document_version_service
from backend.src.adapters.api.routes.document_versions import router as versions_router
from backend.src.domain.entities.document import Document
from backend.src.domain.entities.document_version import DocumentVersion
from backend.src.domain.ports.storage_port import StorageObjectNotFoundError
from backend.src.domain.services.document_version_service import DocumentVersionService
from backend.tests.auth_test_utils import apply_auth_overrides


def _with_uploaded_at(version: DocumentVersion) -> DocumentVersion:
    """Имитация server_default=now() колонки uploaded_at."""
    if version.uploaded_at is None:
        version.uploaded_at = datetime.now(UTC)
    return version


@pytest.fixture
def document() -> Document:
    return Document(
        project_id=uuid4(),
        document_type_id=uuid4(),
        document_name="ПЗ",
        cipher="АБЗ-001-ПЗ",
    )


@pytest.fixture
def version_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.save.side_effect = _with_uploaded_at
    return repo


@pytest.fixture
def document_repo(document) -> AsyncMock:
    repo = AsyncMock()
    repo.get_by_id.return_value = document
    repo.save.side_effect = lambda d: d
    return repo


@pytest.fixture
def service(version_repo, document_repo, fake_storage) -> DocumentVersionService:
    return DocumentVersionService(version_repo, document_repo, fake_storage)


@pytest.fixture
async def client(service):
    app = FastAPI()
    app.include_router(versions_router)
    apply_auth_overrides(app)
    app.dependency_overrides[get_document_version_service] = lambda: service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_upload_version_multipart(client, document, fake_storage):
    """POST multipart: 201, ключ сгенерирован, hash и размер посчитаны сервером."""
    payload = b"%PDF-1.7 version body"

    response = await client.post(
        f"/api/documents/{document.id}/versions",
        data={"version": "v1.0", "change_number": "1"},
        files={"file": ("act.pdf", payload, "application/pdf")},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version"] == "v1.0"
    assert body["s3_key"].startswith(f"documents/{document.id}/v1.0/")
    assert body["hash_sha256"] == hashlib.sha256(payload).hexdigest()
    assert body["size_bytes"] == len(payload)
    assert body["format_original"] == "pdf"
    assert body["change_number"] == 1
    # Байты — только в хранилище, не в JSON.
    assert fake_storage.objects[body["s3_key"]] == payload
    assert "data" not in body


@pytest.mark.asyncio
async def test_upload_version_missing_file(client, document):
    """POST без файла — 422 (Pydantic/FastAPI валидация multipart)."""
    response = await client.post(
        f"/api/documents/{document.id}/versions",
        data={"version": "v1.0"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_upload_version_unknown_document(client, document_repo, document):
    """Документа нет — 400 (доменное правило сервиса)."""
    document_repo.get_by_id.return_value = None

    response = await client.post(
        f"/api/documents/{uuid4()}/versions",
        data={"version": "v1.0"},
        files={"file": ("act.pdf", b"x", "application/pdf")},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_download_version_streams_bytes(client, version_repo, fake_storage):
    """GET .../download — 200 и исходные байты из хранилища."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="documents/d/v1.0/abc",
        file_name="акт.pdf",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=5,
        uploaded_at=datetime.now(UTC),
    )
    version_repo.get_by_id.return_value = version
    fake_storage.objects[version.s3_key] = b"hello"

    response = await client.get(f"/api/document-versions/{version.id}/download")

    assert response.status_code == 200
    assert response.content == b"hello"
    assert "attachment" in response.headers["content-disposition"]
    assert fake_storage.opened == [version.s3_key]


@pytest.mark.asyncio
async def test_download_version_not_found(client, version_repo):
    """Версии нет — 404."""
    version_repo.get_by_id.return_value = None

    response = await client.get(f"/api/document-versions/{uuid4()}/download")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_download_version_object_missing(client, version_repo, fake_storage):
    """Версия есть, объекта в хранилище нет — 404."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="documents/d/v1.0/gone",
        file_name="act.pdf",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1,
        uploaded_at=datetime.now(UTC),
    )
    version_repo.get_by_id.return_value = version

    response = await client.get(f"/api/document-versions/{version.id}/download")

    assert response.status_code == 404
    assert isinstance(fake_storage.objects.get(version.s3_key), type(None))


@pytest.mark.asyncio
async def test_version_read_has_no_file_path(client, version_repo):
    """В ответе — s3_key, поля file_path нет."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="documents/d/v1.0/abc",
        file_name="act.pdf",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1,
        uploaded_at=datetime.now(UTC),
    )
    version_repo.get_by_id.return_value = version

    response = await client.get(f"/api/document-versions/{version.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["s3_key"] == "documents/d/v1.0/abc"
    assert "file_path" not in body


def test_storage_error_type_importable() -> None:
    """StorageObjectNotFoundError — публичный контракт порта (не адаптера)."""
    assert issubclass(StorageObjectNotFoundError, RuntimeError)
