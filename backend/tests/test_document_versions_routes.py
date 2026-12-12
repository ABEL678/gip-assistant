"""Тесты роутов версий ГОСТ-документа (M4: байты — через хранилище).

httpx.AsyncClient + ASGITransport + отдельный FastAPI app + dependency_overrides
(правило AGENTS.md: TestClient с FastAPI 0.143.x не используется).

Долг №1, батч 5 (ветка `fix/gip-isolation-batch5`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард: `document_repo` (ветка `document_id`) и `document_version_repo`
(ветка `version_id`, цепочка версия → документ → проект). Отказ изоляции
проверяется парными кейсами («участник → 200/201» и «чужой → 404 с телом
`NOT_FOUND_DETAIL`») плюс мета-тестом «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки гварда отдают
**существующие** строки (документ и версия на месте, сервис готов отдать
байты), поэтому единственный источник 404 в негативном кейсе — решение
политики доступа, а не «объекта нет» (мутации M1/M2 в записке
`_analysis/gip_debt1_batch5.md`).
"""

import hashlib
from datetime import UTC, datetime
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
    get_document_version_service,
)
from backend.src.adapters.api.routes.document_versions import router as versions_router
from backend.src.domain.entities.document import Document
from backend.src.domain.entities.document_version import DocumentVersion
from backend.src.domain.entities.user import User
from backend.src.domain.services.document_version_service import DocumentVersionService
from backend.tests.auth_test_utils import (
    PERMISSIVE_MEMBERSHIP,
    TEST_USER,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)


def _with_uploaded_at(version: DocumentVersion) -> DocumentVersion:
    """Имитация server_default=now() колонки uploaded_at."""
    if version.uploaded_at is None:
        version.uploaded_at = datetime.now(UTC)
    return version


class _GuardRepos:
    """Репозитории, которые читает живой гвард: документ и его версия есть.

    Пара «документ + версия» живёт в одном проекте: гвард идёт по цепочке
    версия → документ → проект, поэтому 404 в негативном кейсе даёт политика
    доступа (`domain/services/project_access.py`), а не отсутствие строки.
    """

    def __init__(self) -> None:
        self.project_id = uuid4()
        self.document = Document(
            project_id=self.project_id,
            document_type_id=uuid4(),
            document_name="ПЗ",
            cipher="АБЗ-001-ПЗ",
        )
        self.version = DocumentVersion(
            document_id=self.document.id,
            version="v1.0",
            s3_key="documents/guard/v1.0/guard",
            file_name="guard.pdf",
            hash_sha256="b" * 64,
            format_original="pdf",
            size_bytes=1,
            uploaded_at=datetime.now(UTC),
        )

    def document_repo(self) -> AsyncMock:
        return AsyncMock(get_by_id=AsyncMock(return_value=self.document))

    def version_repo(self) -> AsyncMock:
        return AsyncMock(get_by_id=AsyncMock(return_value=self.version))


def _app(
    service: DocumentVersionService,
    *,
    actor: User | None = None,
    member_scope=PERMISSIVE_MEMBERSHIP,
    guard: _GuardRepos | None = None,
) -> FastAPI:
    """Приложение версий документа с **живым** гвардом изоляции."""
    guard = guard or _GuardRepos()
    app = FastAPI()
    app.include_router(versions_router)

    app.dependency_overrides[get_current_user] = lambda: actor or TEST_USER
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_document_repo] = guard.document_repo
    app.dependency_overrides[deps.get_document_version_repo] = guard.version_repo

    app.dependency_overrides[get_document_version_service] = lambda: service
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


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
    app = _app(service)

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
    """Документа нет — 400 (доменное правило сервиса).

    Гвард в бизнес-кейсах видит **свой** существующий документ (фейк гварда
    отдельный), поэтому 400 приходит из сервиса, а не из изоляции; отказ
    изоляции проверяют изоляционные кейсы ниже.
    """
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
    """Версии нет — 404.

    Гвард видит свою существующую версию, поэтому этот 404 — собственный ответ
    роута (`ValueError` сервиса), а не отказ изоляции; тело отличается от
    `NOT_FOUND_DETAIL`.
    """
    version_repo.get_by_id.return_value = None

    response = await client.get(f"/api/document-versions/{uuid4()}/download")

    assert response.status_code == 404
    assert response.json()["detail"] != NOT_FOUND_DETAIL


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


# ============================================================
# Изоляция версий документа по членству (долг №1, батч 5)
# ============================================================


def test_guard_is_not_stubbed(service):
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутера: тогда изоляционные кейсы снова ничего не докажут.
    """
    app = _app(service)

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    router_guards = {item.dependency for item in versions_router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер версий документа потерял гвард изоляции: изоляционные кейсы "
        "модуля перестанут что-либо доказывать"
    )
    assert require_permission in router_guards, (
        "роутер версий документа потерял ролевой гейт: отказ по роли больше "
        "не отличим от отказа изоляции"
    )


@pytest.mark.asyncio
async def test_foreign_document_version_404(service, version_repo, document_repo):
    """Чужая версия не читается и не грузится, чужой документ не принимает файл.

    Строки существуют (фейки гварда отдают их), сервис готов отдать байты,
    поэтому при снятой защите кейс получает 200/201 и падает — он измеряет
    именно отказ гварда.
    """
    guard = _GuardRepos()
    version_repo.get_by_id.return_value = guard.version
    document_repo.get_by_id.return_value = guard.document
    app = _app(service, actor=make_actor(), member_scope=uuid4(), guard=guard)

    async with _client(app) as client:
        listed = await client.get(f"/api/document-versions/{guard.version.id}")
        downloaded = await client.get(
            f"/api/document-versions/{guard.version.id}/download"
        )
        uploaded = await client.post(
            f"/api/documents/{guard.document.id}/versions",
            data={"version": "v1.0"},
            files={"file": ("act.pdf", b"x", "application/pdf")},
        )

    for response in (listed, downloaded, uploaded):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_member_document_version_200(
    service, version_repo, document_repo, fake_storage
):
    """Участник проекта видит версию, грузит байты и принимает новую версию.

    Парный позитив к `test_foreign_document_version_404`: та же пара строк и те
    же запросы, меняется только членство актора — иначе негатив доказывал бы
    лишь «что-то не работает».
    """
    guard = _GuardRepos()
    version_repo.get_by_id.return_value = guard.version
    document_repo.get_by_id.return_value = guard.document
    fake_storage.objects[guard.version.s3_key] = b"hello"
    app = _app(
        service, actor=make_actor(), member_scope=guard.project_id, guard=guard
    )

    async with _client(app) as client:
        listed = await client.get(f"/api/document-versions/{guard.version.id}")
        downloaded = await client.get(
            f"/api/document-versions/{guard.version.id}/download"
        )
        uploaded = await client.post(
            f"/api/documents/{guard.document.id}/versions",
            data={"version": "v1.0"},
            files={"file": ("act.pdf", b"%PDF-1.7", "application/pdf")},
        )

    assert listed.status_code == 200, listed.text
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == b"hello"
    assert uploaded.status_code == 201, uploaded.text
