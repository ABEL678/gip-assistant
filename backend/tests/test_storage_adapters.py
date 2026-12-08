"""Тесты слоя хранения (M4): фабрика, локальный адаптер, S3-адаптер."""

import shutil
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from backend.src.adapters.storage import build_storage
from backend.src.adapters.storage.local_storage_adapter import LocalStorageAdapter
from backend.src.adapters.storage.s3_storage_adapter import S3StorageAdapter
from backend.src.config import Settings
from backend.src.domain.ports.storage_port import (
    StorageError,
    StorageObjectNotFoundError,
)


@pytest.fixture
def storage_dir() -> Path:
    """Временная директория внутри репо (tmp_path блокируется sandbox'ом)."""
    path = Path("backend/uploads/_pytest_tmp") / str(uuid4())
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)



def _settings(**overrides) -> Settings:
    base = {
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_DIR": "backend/uploads",
        "S3_ENDPOINT_URL": "",
        "S3_REGION": "",
        "S3_BUCKET": "",
        "S3_ACCESS_KEY": "",
        "S3_SECRET_KEY": "",
    }
    base.update(overrides)
    return Settings(**base)


# ---------- Фабрика ----------


def test_build_storage_local():
    """STORAGE_BACKEND=local → LocalStorageAdapter с базовой директорией."""
    storage = build_storage(_settings(STORAGE_BACKEND="local"))

    assert isinstance(storage, LocalStorageAdapter)
    assert storage.base_dir == Path("backend/uploads")


def test_build_storage_s3():
    """STORAGE_BACKEND=s3 → S3StorageAdapter с настройками из Settings."""
    storage = build_storage(
        _settings(
            STORAGE_BACKEND="s3",
            S3_ENDPOINT_URL="https://s3.example.ru",
            S3_REGION="ru-1",
            S3_BUCKET="gip-documents",
        )
    )

    assert isinstance(storage, S3StorageAdapter)


def test_build_storage_default_is_local():
    """Пустой/пробельный STORAGE_BACKEND трактуется как local."""
    assert isinstance(build_storage(_settings(STORAGE_BACKEND="")), LocalStorageAdapter)
    assert isinstance(build_storage(_settings(STORAGE_BACKEND=" LOCAL ")), LocalStorageAdapter)


def test_build_storage_unknown_backend():
    """Неизвестный STORAGE_BACKEND → ValueError."""
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        build_storage(_settings(STORAGE_BACKEND="ftp"))


# ---------- Локальный адаптер ----------


@pytest.mark.asyncio
async def test_local_storage_roundtrip(storage_dir):
    """save/open/exists/delete на локальном FS."""
    storage = LocalStorageAdapter(storage_dir)

    key = await storage.save("documents/d1/v1.0/a", b"payload", "text/plain")

    assert key == "documents/d1/v1.0/a"
    assert (storage_dir / "documents" / "d1" / "v1.0" / "a").read_bytes() == b"payload"
    assert await storage.exists(key) is True
    assert await storage.open(key) == b"payload"

    await storage.delete(key)

    assert await storage.exists(key) is False


@pytest.mark.asyncio
async def test_local_storage_open_missing(storage_dir):
    """Нет файла → StorageObjectNotFoundError."""
    storage = LocalStorageAdapter(storage_dir)

    with pytest.raises(StorageObjectNotFoundError):
        await storage.open("documents/none")


@pytest.mark.asyncio
async def test_local_storage_delete_missing_is_noop(storage_dir):
    """Удаление отсутствующего объекта ошибкой не считается."""
    storage = LocalStorageAdapter(storage_dir)

    await storage.delete("documents/none")


@pytest.mark.asyncio
async def test_local_storage_rejects_path_escape(storage_dir):
    """Ключ с выходом за базовую директорию отклоняется."""
    storage = LocalStorageAdapter(storage_dir / "store")

    with pytest.raises(StorageError, match="за пределы"):
        await storage.save("../../etc/passwd", b"x")


@pytest.mark.asyncio
async def test_local_storage_accepts_absolute_legacy_path(storage_dir):
    """Абсолютный ключ (старый file_path) читается как есть."""
    legacy = storage_dir.resolve() / "legacy.pdf"
    legacy.write_bytes(b"old")
    storage = LocalStorageAdapter(storage_dir / "store")

    assert await storage.open(str(legacy)) == b"old"


@pytest.mark.asyncio
async def test_local_storage_empty_key(storage_dir):
    """Пустой ключ → StorageError."""
    storage = LocalStorageAdapter(storage_dir)

    with pytest.raises(StorageError, match="Пустой ключ"):
        await storage.exists("")


# ---------- S3-адаптер (botocore Stubber, без сети) ----------


def _s3_adapter() -> S3StorageAdapter:
    return S3StorageAdapter(
        endpoint_url="https://s3.example.ru",
        region="ru-1",
        bucket="gip-documents",
        access_key="test-key",
        secret_key="test-secret",
    )


def _stubbed_client(adapter: S3StorageAdapter) -> Stubber:
    """Подменить boto3-клиент адаптера на клиент со Stubber (сеть не нужна)."""
    client = adapter._get_client()
    stubber = Stubber(client)
    stubber.activate()
    return stubber


@pytest.mark.asyncio
async def test_s3_save_and_open(monkeypatch):
    """save/open идут через boto3 и возвращают байты."""
    adapter = _s3_adapter()
    stubber = _stubbed_client(adapter)
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": "gip-documents",
            "Key": "documents/d1/v1.0/a",
            "Body": b"payload",
            "ContentType": "text/plain",
        },
    )
    body = StreamingBody(BytesIO(b"payload"), len(b"payload"))
    stubber.add_response(
        "get_object",
        {"Body": body},
        {"Bucket": "gip-documents", "Key": "documents/d1/v1.0/a"},
    )

    try:
        assert (
            await adapter.save("documents/d1/v1.0/a", b"payload", "text/plain")
            == "documents/d1/v1.0/a"
        )
        assert await adapter.open("documents/d1/v1.0/a") == b"payload"
    finally:
        stubber.deactivate()


@pytest.mark.asyncio
async def test_s3_open_missing_maps_to_not_found():
    """NoSuchKey от S3 → StorageObjectNotFoundError."""
    adapter = _s3_adapter()
    stubber = _stubbed_client(adapter)
    stubber.add_client_error("get_object", service_error_code="NoSuchKey")

    try:
        with pytest.raises(StorageObjectNotFoundError):
            await adapter.open("documents/none")
    finally:
        stubber.deactivate()


@pytest.mark.asyncio
async def test_s3_exists_false_on_404():
    """head_object 404 → exists() == False."""
    adapter = _s3_adapter()
    stubber = _stubbed_client(adapter)
    stubber.add_client_error("head_object", service_error_code="404")

    try:
        assert await adapter.exists("documents/none") is False
    finally:
        stubber.deactivate()


@pytest.mark.asyncio
async def test_s3_delete_calls_api():
    """delete_object вызывается один раз."""
    adapter = _s3_adapter()
    stubber = _stubbed_client(adapter)
    stubber.add_response(
        "delete_object",
        {},
        {"Bucket": "gip-documents", "Key": "documents/d1/v1.0/a"},
    )

    try:
        await adapter.delete("documents/d1/v1.0/a")
        stubber.assert_no_pending_responses()
    finally:
        stubber.deactivate()


@pytest.mark.asyncio
async def test_s3_requires_bucket():
    """Без S3_BUCKET любой вызов → StorageError."""
    adapter = S3StorageAdapter(
        endpoint_url="",
        region="",
        bucket="",
        access_key="",
        secret_key="",
    )

    with pytest.raises(StorageError, match="S3_BUCKET"):
        await adapter.save("k", b"x")


@pytest.mark.asyncio
async def test_s3_save_without_content_type():
    """content_type=None не передаёт ContentType в put_object."""
    adapter = _s3_adapter()
    stubber = _stubbed_client(adapter)
    stubber.add_response(
        "put_object",
        {},
        {"Bucket": "gip-documents", "Key": "k", "Body": ANY},
    )

    try:
        await adapter.save("k", b"x")
    finally:
        stubber.deactivate()
