"""DocumentVersionService — бизнес-логика версий ГОСТ-документов.

Реализация ТЗ 4.4, раздел 16. Спека 8.0 §0.3 п.10: байты файлов живут
только в хранилище (`StoragePort`), в БД — ключ объекта `s3_key`,
размер и checksum (считает сервер).
"""

import hashlib
import logging
from uuid import UUID, uuid4

from backend.src.domain.entities.document import Document
from backend.src.domain.entities.document_version import DocumentVersion
from backend.src.domain.ports.repositories import (
    DocumentRepository,
    DocumentVersionRepository,
)
from backend.src.domain.ports.storage_port import StorageError, StoragePort

logger = logging.getLogger(__name__)

# Верхний предел размера файла версии: 50 МБ (как у файлов-исходников premises).
MAX_DOCUMENT_SIZE_BYTES = 50 * 1024 * 1024


def build_document_object_key(document_id: UUID, version: str) -> str:
    """Ключ объекта версии в хранилище: documents/{document_id}/{version}/{uuid}."""
    return f"documents/{document_id}/{version}/{uuid4()}"


class DocumentVersionService:
    """Сервис работы с версиями ГОСТ-документов."""

    def __init__(
        self,
        version_repo: DocumentVersionRepository,
        document_repo: DocumentRepository,
        storage_port: StoragePort,
    ) -> None:
        self._version_repo = version_repo
        self._document_repo = document_repo
        self._storage_port = storage_port

    async def create(
        self,
        document_id: UUID,
        version: str,
        s3_key: str,
        file_name: str,
        hash_sha256: str,
        format_original: str,
        size_bytes: int,
        change_number: int | None = None,
        format_archive: str | None = None,
        uploaded_by: UUID | None = None,
    ) -> DocumentVersion:
        """Создать версию ГОСТ-документа по уже сохранённому объекту."""
        await self._require_document(document_id)

        document_version = DocumentVersion(
            document_id=document_id,
            version=version,
            s3_key=s3_key,
            file_name=file_name,
            hash_sha256=hash_sha256,
            format_original=format_original,
            size_bytes=size_bytes,
            change_number=change_number,
            format_archive=format_archive,
            uploaded_by=uploaded_by,
        )
        return await self._version_repo.save(document_version)

    async def upload(
        self,
        document_id: UUID,
        version: str,
        file_name: str,
        data: bytes,
        *,
        content_type: str | None = None,
        format_original: str | None = None,
        change_number: int | None = None,
        format_archive: str | None = None,
        uploaded_by: UUID | None = None,
    ) -> DocumentVersion:
        """Загрузить файл версии: байты — в хранилище, метаданные — в БД.

        Ключ объекта, размер и SHA-256 считает сервер, а не клиент.
        """
        if not data:
            raise ValueError("Файл версии пуст")
        if len(data) > MAX_DOCUMENT_SIZE_BYTES:
            raise ValueError("Файл версии больше 50 МБ")

        await self._require_document(document_id)

        s3_key = build_document_object_key(document_id, version)
        await self._storage_port.save(s3_key, data, content_type)

        document_version = DocumentVersion(
            document_id=document_id,
            version=version,
            s3_key=s3_key,
            file_name=file_name,
            hash_sha256=hashlib.sha256(data).hexdigest(),
            format_original=format_original or _format_from_name(file_name),
            size_bytes=len(data),
            change_number=change_number,
            format_archive=format_archive,
            uploaded_by=uploaded_by,
        )
        try:
            return await self._version_repo.save(document_version)
        except Exception:
            # Метаданные не сохранены — не оставляем осиротевший объект.
            await self._storage_port.delete(s3_key)
            raise

    async def download(self, id: UUID) -> tuple[DocumentVersion, bytes]:
        """Прочитать файл версии из хранилища.

        Raises:
            ValueError: версия не найдена.
            StorageObjectNotFoundError: объекта по ключу нет.
        """
        version = await self._version_repo.get_by_id(id)
        if version is None:
            raise ValueError(f"Версия {id} не найдена")
        return version, await self._storage_port.open(version.s3_key)

    async def get_by_id(self, id: UUID) -> DocumentVersion | None:
        return await self._version_repo.get_by_id(id)

    async def list_by_document(self, document_id: UUID) -> list[DocumentVersion]:
        return await self._version_repo.list_by_document(document_id)

    async def get_current(self, document_id: UUID) -> DocumentVersion | None:
        return await self._version_repo.get_current(document_id)

    async def set_current(self, document_id: UUID, version_id: UUID) -> None:
        """Сделать version_id текущей для document_id.

        Raises:
            ValueError: если документ или версия не найдены, или версия не принадлежит документу.
        """
        # Валидация 1: документ существует
        document = await self._require_document(document_id)

        # Валидация 2: версия существует
        version = await self._version_repo.get_by_id(version_id)
        if version is None:
            raise ValueError(f"Версия {version_id} не найдена")

        # Валидация 3: версия принадлежит документу
        if version.document_id != document_id:
            raise ValueError(
                f"Версия {version_id} не принадлежит документу {document_id}"
            )

        # Атомарно: сбросить is_current у прежней, установить у новой
        await self._version_repo.set_current(document_id, version_id)

        # Денормализация: обновить document.current_version_id
        document.current_version_id = version_id
        await self._document_repo.save(document)

    async def delete(self, id: UUID) -> bool:
        """Удалить версию ГОСТ-документа и её объект в хранилище.

        Возвращает True, если удалено. False, если не найдено.
        Если удаляется текущая версия — document.current_version_id сбрасывается в None.
        """
        version = await self._version_repo.get_by_id(id)
        if version is None:
            return False

        # Если удаляем текущую версию — сбросить current_version_id у документа
        # ДО удаления, чтобы не осталось висячей ссылки.
        if version.is_current:
            document = await self._document_repo.get_by_id(version.document_id)
            if document is not None:
                document.current_version_id = None
                await self._document_repo.save(document)

        await self._version_repo.delete(id)

        # Объект в хранилище удаляем best-effort: строка в БД уже удалена,
        # сбой хранилища не должен откатывать транзакцию.
        try:
            await self._storage_port.delete(version.s3_key)
        except StorageError:
            logger.warning(
                "storage_delete_failed version_id=%s key=%s", id, version.s3_key
            )
        return True

    # ---------- Helpers ----------

    async def _require_document(self, document_id: UUID) -> Document:
        document = await self._document_repo.get_by_id(document_id)
        if document is None:
            raise ValueError(f"Документ {document_id} не найден")
        return document


def _format_from_name(file_name: str) -> str:
    """Формат оригинала по расширению имени файла (pdf, docx, ...)."""
    _, _, extension = file_name.rpartition(".")
    return extension.strip().lower() or "bin"
