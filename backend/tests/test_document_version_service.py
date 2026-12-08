"""Тесты DocumentVersionService."""

import hashlib
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.domain.entities.document import Document
from backend.src.domain.entities.document_version import DocumentVersion
from backend.src.domain.services.document_version_service import DocumentVersionService


@pytest.fixture
def version_repo():
    return AsyncMock()


@pytest.fixture
def document_repo():
    return AsyncMock()


@pytest.fixture
def service(version_repo, document_repo, fake_storage):
    return DocumentVersionService(version_repo, document_repo, fake_storage)


@pytest.fixture
def document_id():
    return uuid4()


@pytest.fixture
def document(document_id):
    return Document(
        project_id=uuid4(),
        document_type_id=uuid4(),
        document_name="ПЗ",
        cipher="АБЗ-001-ПЗ",
    )


# ---------- Создание версии ----------


@pytest.mark.asyncio
async def test_create_minimal(version_repo, document_repo, service, document_id, document):
    """Создание версии с минимальным набором полей."""
    document_repo.get_by_id.return_value = document
    version_repo.save.side_effect = lambda v: v

    result = await service.create(
        document_id=document_id,
        version="v1.0",
        s3_key="/files/v1.pdf",
        file_name="v1.pdf",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
    )

    assert result.version == "v1.0"
    assert result.document_id == document_id
    assert result.hash_sha256 == "a" * 64
    assert result.size_bytes == 1024
    assert result.is_current is False
    assert result.change_number is None
    assert result.format_archive is None
    version_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_create_with_all_fields(version_repo, document_repo, service, document_id, document):
    """Создание версии со всеми полями."""
    document_repo.get_by_id.return_value = document
    version_repo.save.side_effect = lambda v: v

    uploaded_by = uuid4()
    result = await service.create(
        document_id=document_id,
        version="v1.1",
        s3_key="/files/v1_1.pdf",
        file_name="v1_1.pdf",
        hash_sha256="b" * 64,
        format_original="pdf",
        size_bytes=2048,
        change_number=1,
        format_archive="zip",
        uploaded_by=uploaded_by,
    )

    assert result.version == "v1.1"
    assert result.change_number == 1
    assert result.format_archive == "zip"
    assert result.uploaded_by == uploaded_by
    assert result.size_bytes == 2048


@pytest.mark.asyncio
async def test_create_rejects_missing_document(version_repo, document_repo, service):
    """document_id не найден → ValueError."""
    document_repo.get_by_id.return_value = None

    with pytest.raises(ValueError, match="не найден"):
        await service.create(
            document_id=uuid4(),
            version="v1.0",
            s3_key="/f",
            file_name="f",
            hash_sha256="a" * 64,
            format_original="pdf",
            size_bytes=1,
        )

    version_repo.save.assert_not_called()


# ---------- Чтение ----------


@pytest.mark.asyncio
async def test_get_by_id_found(version_repo, service):
    """get_by_id возвращает версию, если найдена."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="/f",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
    )
    version_repo.get_by_id.return_value = version

    result = await service.get_by_id(version.id)

    assert result is version
    version_repo.get_by_id.assert_called_once_with(version.id)


@pytest.mark.asyncio
async def test_get_by_id_not_found(version_repo, service):
    """get_by_id возвращает None, если не найдена."""
    version_repo.get_by_id.return_value = None

    result = await service.get_by_id(uuid4())

    assert result is None


@pytest.mark.asyncio
async def test_list_by_document(version_repo, service):
    """list_by_document возвращает список версий."""
    v1 = DocumentVersion(
        document_id=uuid4(), version="v1.0", s3_key="/f1", file_name="f1",
        hash_sha256="a" * 64, format_original="pdf", size_bytes=1024,
    )
    v2 = DocumentVersion(
        document_id=v1.document_id, version="v1.1", s3_key="/f2", file_name="f2",
        hash_sha256="b" * 64, format_original="pdf", size_bytes=2048,
    )
    version_repo.list_by_document.return_value = [v1, v2]

    result = await service.list_by_document(v1.document_id)

    assert len(result) == 2
    assert result[0].version == "v1.0"
    assert result[1].version == "v1.1"


@pytest.mark.asyncio
async def test_get_current_found(version_repo, service):
    """get_current возвращает версию, если is_current=True."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="/f",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
        is_current=True,
    )
    version_repo.get_current.return_value = version

    result = await service.get_current(version.document_id)

    assert result is version


@pytest.mark.asyncio
async def test_get_current_not_found(version_repo, service):
    """get_current возвращает None, если нет текущей версии."""
    version_repo.get_current.return_value = None

    result = await service.get_current(uuid4())

    assert result is None


# ---------- set_current ----------


@pytest.mark.asyncio
async def test_set_current_success(version_repo, document_repo, service, document_id, document):
    """set_current работает при всех валидных данных."""
    document_repo.get_by_id.return_value = document
    version = DocumentVersion(
        document_id=document_id,
        version="v1.0",
        s3_key="/f",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
    )
    version_repo.get_by_id.return_value = version
    version_repo.set_current.return_value = None
    document_repo.save.side_effect = lambda d: d

    await service.set_current(document_id, version.id)

    version_repo.set_current.assert_called_once_with(document_id, version.id)
    document_repo.save.assert_called_once_with(document)
    assert document.current_version_id == version.id


@pytest.mark.asyncio
async def test_set_current_rejects_missing_document(version_repo, document_repo, service):
    """document_id не найден → ValueError."""
    document_repo.get_by_id.return_value = None

    with pytest.raises(ValueError, match="не найден"):
        await service.set_current(uuid4(), uuid4())

    version_repo.set_current.assert_not_called()


@pytest.mark.asyncio
async def test_set_current_rejects_missing_version(version_repo, document_repo, service, document):
    """version_id не найден → ValueError."""
    document_repo.get_by_id.return_value = document
    version_repo.get_by_id.return_value = None

    with pytest.raises(ValueError, match="не найдена"):
        await service.set_current(document.id, uuid4())

    version_repo.set_current.assert_not_called()


@pytest.mark.asyncio
async def test_set_current_rejects_mismatched_document(version_repo, document_repo, service, document_id, document):
    """version_id принадлежит другому документу → ValueError."""
    document_repo.get_by_id.return_value = document
    wrong_version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="/f",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
    )
    version_repo.get_by_id.return_value = wrong_version

    with pytest.raises(ValueError, match="не принадлежит"):
        await service.set_current(document_id, wrong_version.id)

    version_repo.set_current.assert_not_called()


# ---------- Удаление ----------


@pytest.mark.asyncio
async def test_delete_non_current_version(version_repo, document_repo, service, fake_storage):
    """Удаление не-текущей версии — document.current_version_id не трогается."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="documents/doc/v1.0/1",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
        is_current=False,
    )
    version_repo.get_by_id.return_value = version

    result = await service.delete(version.id)

    assert result is True
    version_repo.delete.assert_called_once_with(version.id)
    document_repo.save.assert_not_called()
    document_repo.get_by_id.assert_not_called()
    # Объект в хранилище удаляется вместе с версией.
    assert fake_storage.deleted == [version.s3_key]


@pytest.mark.asyncio
async def test_delete_current_version_resets_document(version_repo, document_repo, service, document):
    """Удаление текущей версии — сбрасывает document.current_version_id."""
    version = DocumentVersion(
        document_id=document.id,
        version="v1.0",
        s3_key="/f",
        file_name="f",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=1024,
        is_current=True,
    )
    version_repo.get_by_id.return_value = version
    document_repo.get_by_id.return_value = document
    document_repo.save.side_effect = lambda d: d

    result = await service.delete(version.id)

    assert result is True
    version_repo.delete.assert_called_once_with(version.id)
    document_repo.save.assert_called_once_with(document)
    assert document.current_version_id is None


@pytest.mark.asyncio
async def test_delete_not_found(version_repo, service):
    """Удаление несуществующей версии → False."""
    version_repo.get_by_id.return_value = None

    result = await service.delete(uuid4())

    assert result is False
    version_repo.delete.assert_not_called()


# ---------- Загрузка файла в хранилище (M4) ----------


@pytest.mark.asyncio
async def test_upload_saves_bytes_with_generated_key(
    version_repo, document_repo, service, document_id, document, fake_storage
):
    """upload кладёт байты в хранилище под сгенерированным ключом."""
    document_repo.get_by_id.return_value = document
    version_repo.save.side_effect = lambda v: v
    payload = b"%PDF-1.7 test bytes"

    result = await service.upload(
        document_id=document_id,
        version="v1.0",
        file_name="act.pdf",
        data=payload,
        content_type="application/pdf",
    )

    assert len(fake_storage.saved) == 1
    key, saved_data, content_type = fake_storage.saved[0]
    assert key == result.s3_key
    assert key.startswith(f"documents/{document_id}/v1.0/")
    assert saved_data == payload
    assert content_type == "application/pdf"
    # Размер и checksum считает сервер, а не клиент.
    assert result.size_bytes == len(payload)
    assert result.hash_sha256 == hashlib.sha256(payload).hexdigest()
    assert result.format_original == "pdf"
    version_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_upload_keys_are_unique(
    version_repo, document_repo, service, document_id, document, fake_storage
):
    """Два upload одной версии не перезаписывают объекты друг друга."""
    document_repo.get_by_id.return_value = document
    version_repo.save.side_effect = lambda v: v

    first = await service.upload(
        document_id=document_id, version="v1.0", file_name="a.pdf", data=b"one"
    )
    second = await service.upload(
        document_id=document_id, version="v1.0", file_name="a.pdf", data=b"two"
    )

    assert first.s3_key != second.s3_key
    assert set(fake_storage.objects) == {first.s3_key, second.s3_key}


@pytest.mark.asyncio
async def test_upload_rejects_empty_file(version_repo, document_repo, service, fake_storage):
    """Пустой файл — ValueError, в хранилище ничего не пишется."""
    with pytest.raises(ValueError, match="пуст"):
        await service.upload(
            document_id=uuid4(), version="v1.0", file_name="a.pdf", data=b""
        )

    assert fake_storage.saved == []
    version_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_upload_rejects_too_large_file(
    version_repo, document_repo, service, fake_storage, monkeypatch
):
    """Файл больше лимита (50 МБ) — ValueError до записи в хранилище (N8)."""
    import backend.src.domain.services.document_version_service as dvs

    monkeypatch.setattr(dvs, "MAX_DOCUMENT_SIZE_BYTES", 4)
    document_repo.get_by_id.return_value = Document(
        project_id=uuid4(),
        document_type_id=uuid4(),
        document_name="ПЗ",
    )

    with pytest.raises(ValueError, match="больше"):
        await service.upload(
            document_id=uuid4(), version="v1.0", file_name="a.pdf", data=b"12345"
        )

    assert fake_storage.saved == []
    version_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_upload_accepts_file_at_size_limit(
    version_repo, document_repo, service, fake_storage, monkeypatch
):
    """Файл ровно по лимиту проходит (граница не ломает загрузку)."""
    import backend.src.domain.services.document_version_service as dvs

    monkeypatch.setattr(dvs, "MAX_DOCUMENT_SIZE_BYTES", 4)
    document_repo.get_by_id.return_value = Document(
        project_id=uuid4(),
        document_type_id=uuid4(),
        document_name="ПЗ",
    )
    version_repo.save.side_effect = lambda v: v

    result = await service.upload(
        document_id=uuid4(), version="v1.0", file_name="a.pdf", data=b"1234"
    )

    assert result.size_bytes == 4
    assert len(fake_storage.saved) == 1


@pytest.mark.asyncio
async def test_upload_rejects_missing_document(
    version_repo, document_repo, service, fake_storage
):
    """Документа нет — ValueError, объект не создаётся."""
    document_repo.get_by_id.return_value = None

    with pytest.raises(ValueError, match="не найден"):
        await service.upload(
            document_id=uuid4(), version="v1.0", file_name="a.pdf", data=b"x"
        )

    assert fake_storage.saved == []
    version_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_upload_removes_object_when_db_save_fails(
    version_repo, document_repo, service, document_id, document, fake_storage
):
    """Сбой записи в БД не оставляет осиротевший объект в хранилище."""
    document_repo.get_by_id.return_value = document
    version_repo.save.side_effect = RuntimeError("db down")

    with pytest.raises(RuntimeError, match="db down"):
        await service.upload(
            document_id=document_id, version="v1.0", file_name="a.pdf", data=b"x"
        )

    assert fake_storage.objects == {}
    assert len(fake_storage.deleted) == 1


# ---------- Скачивание файла из хранилища (M4) ----------


@pytest.mark.asyncio
async def test_download_returns_bytes_from_storage(version_repo, service, fake_storage):
    """download читает объект по s3_key версии."""
    version = DocumentVersion(
        document_id=uuid4(),
        version="v1.0",
        s3_key="documents/doc/v1.0/abc",
        file_name="act.pdf",
        hash_sha256="a" * 64,
        format_original="pdf",
        size_bytes=4,
    )
    version_repo.get_by_id.return_value = version
    fake_storage.objects[version.s3_key] = b"data"

    found, data = await service.download(version.id)

    assert found is version
    assert data == b"data"
    assert fake_storage.opened == [version.s3_key]


@pytest.mark.asyncio
async def test_download_missing_version(version_repo, service):
    """download несуществующей версии → ValueError."""
    version_repo.get_by_id.return_value = None

    with pytest.raises(ValueError, match="не найдена"):
        await service.download(uuid4())

