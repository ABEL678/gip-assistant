"""Адаптеры хранилища файлов (M4).

Порт — `domain/ports/storage_port.py`. Сборка адаптера — только в
Composition Root (`backend/src/bootstrap.py`), здесь только фабрика.
"""

from backend.src.adapters.storage.local_storage_adapter import LocalStorageAdapter
from backend.src.config import Settings
from backend.src.domain.ports.storage_port import StoragePort

STORAGE_BACKEND_LOCAL = "local"
STORAGE_BACKEND_S3 = "s3"


def build_storage(app_settings: Settings) -> StoragePort:
    """Собрать хранилище по `settings.STORAGE_BACKEND`.

    Raises:
        ValueError: неизвестное значение STORAGE_BACKEND.
    """
    backend = (app_settings.STORAGE_BACKEND or STORAGE_BACKEND_LOCAL).strip().lower()

    if backend == STORAGE_BACKEND_LOCAL:
        return LocalStorageAdapter(app_settings.STORAGE_LOCAL_DIR)

    if backend == STORAGE_BACKEND_S3:
        # Ленивый импорт: boto3 нужен только при STORAGE_BACKEND=s3.
        from backend.src.adapters.storage.s3_storage_adapter import (
            S3StorageAdapter,
        )

        return S3StorageAdapter(
            endpoint_url=app_settings.S3_ENDPOINT_URL,
            region=app_settings.S3_REGION,
            bucket=app_settings.S3_BUCKET,
            access_key=app_settings.S3_ACCESS_KEY,
            secret_key=app_settings.S3_SECRET_KEY,
        )

    raise ValueError(f"Неизвестный STORAGE_BACKEND: {app_settings.STORAGE_BACKEND!r}")
