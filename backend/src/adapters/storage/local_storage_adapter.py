"""Локальный адаптер хранилища (dev).

Ключ объекта — относительный путь внутри базовой директории. Абсолютный
ключ используется как есть: это совместимость со старыми `file_path`,
которые уже лежат в БД (см. scripts/migrate_files_to_s3.py).
"""

import asyncio
from pathlib import Path

from backend.src.domain.ports.storage_port import (
    StorageError,
    StorageObjectNotFoundError,
    StoragePort,
)


class LocalStorageAdapter(StoragePort):
    """Хранилище на локальной файловой системе."""

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    async def save(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
    ) -> str:
        """Записать байты в файл (content_type локальному FS не нужен)."""
        await asyncio.to_thread(self._write, key, data)
        return key

    async def open(self, key: str) -> bytes:
        return await asyncio.to_thread(self._read, key)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._remove, key)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._resolve(key).is_file)

    def get_presigned_url(self, key: str, ttl_seconds: int) -> str:
        """Локальный FS не умеет presigned: presigned — свойство S3-контура."""
        raise NotImplementedError(
            "LocalStorageAdapter не поддерживает presigned URL: "
            "используйте S3-бэкенд или прямой роут скачивания"
        )

    # ---------- Sync helpers (в asyncio.to_thread) ----------

    def _resolve(self, key: str) -> Path:
        """Ключ → путь. Относительный — внутри base_dir, абсолютный — как есть."""
        if not key:
            raise StorageError("Пустой ключ объекта")

        path = Path(key)
        if path.is_absolute():
            return path

        root = self._base_dir.resolve()
        resolved = (root / path).resolve()
        if not resolved.is_relative_to(root):
            raise StorageError(
                f"Ключ {key!r} выходит за пределы хранилища {root}"
            )
        return resolved

    def _write(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def _read(self, key: str) -> bytes:
        path = self._resolve(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as err:
            raise StorageObjectNotFoundError(f"Объект {key!r} не найден") from err

    def _remove(self, key: str) -> None:
        self._resolve(key).unlink(missing_ok=True)
