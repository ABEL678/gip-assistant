"""Роуты для версий ГОСТ-документов.

POST   /api/documents/{id}/versions                              — загрузить версию (multipart)
GET    /api/documents/{id}/versions/current                      — текущая версия
GET    /api/documents/{id}/versions                              — список версий
GET    /api/document-versions/{id}                               — версия по ID
GET    /api/document-versions/{id}/download                      — скачать файл версии
PATCH  /api/documents/{id}/versions/{version_id}/set-current     — сделать текущей
DELETE /api/document-versions/{id}                               — удалить версию

Спека 8.0 §0.3 п.10: байты файлов не в JSON-payload — загрузка идёт
multipart-ом, выдача — потоком (`StreamingResponse`) из `StoragePort`.
"""

from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import DocumentVersionServiceDep
from backend.src.application.dto.document_version import DocumentVersionRead
from backend.src.domain.ports.storage_port import (
    StorageError,
    StorageObjectNotFoundError,
)
from backend.src.domain.services.document_version_service import (
    MAX_DOCUMENT_SIZE_BYTES,
)

router = APIRouter(
    prefix="/api",
    tags=["document-versions"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)

_CHUNK_SIZE = 64 * 1024


# ---------- Document Versions ----------


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentVersionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Загрузить версию ГОСТ-документа",
)
async def create_document_version(
    document_id: UUID,
    service: DocumentVersionServiceDep,
    file: Annotated[UploadFile, File(description="Файл версии документа")],
    version: Annotated[str, Form(min_length=1, max_length=20)],
    change_number: Annotated[int | None, Form(ge=0)] = None,
    format_archive: Annotated[str | None, Form(max_length=20)] = None,
) -> DocumentVersionRead:
    # Ключ объекта, размер и SHA-256 считает сервис, а не клиент.
    # Ранний отказ по size (если парсер его знает) — до чтения файла в память.
    if file.size is not None and file.size > MAX_DOCUMENT_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл версии больше 50 МБ",
        )
    data = await file.read()
    try:
        created = await service.upload(
            document_id=document_id,
            version=version,
            file_name=file.filename or "document.bin",
            data=data,
            content_type=file.content_type,
            change_number=change_number,
            format_archive=format_archive,
            uploaded_by=None,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except StorageError as err:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Хранилище файлов недоступно",
        ) from err
    return DocumentVersionRead.model_validate(created, from_attributes=True)


@router.get(
    "/documents/{document_id}/versions/current",
    response_model=DocumentVersionRead,
    summary="Текущая версия ГОСТ-документа",
)
async def get_current_document_version(
    document_id: UUID,
    service: DocumentVersionServiceDep,
) -> DocumentVersionRead:
    # ВАЖНО: /current объявлен раньше /versions — иначе FastAPI запутается
    version = await service.get_current(document_id)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Current version for document {document_id} not found",
        )
    return DocumentVersionRead.model_validate(version, from_attributes=True)


@router.get(
    "/documents/{document_id}/versions",
    response_model=list[DocumentVersionRead],
    summary="Список версий ГОСТ-документа",
)
async def list_document_versions(
    document_id: UUID,
    service: DocumentVersionServiceDep,
) -> list[DocumentVersionRead]:
    versions = await service.list_by_document(document_id)
    return [
        DocumentVersionRead.model_validate(v, from_attributes=True) for v in versions
    ]


@router.get(
    "/document-versions/{version_id}",
    response_model=DocumentVersionRead,
    summary="Версия ГОСТ-документа по ID",
)
async def get_document_version(
    version_id: UUID,
    service: DocumentVersionServiceDep,
) -> DocumentVersionRead:
    version = await service.get_by_id(version_id)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DocumentVersion {version_id} not found",
        )
    return DocumentVersionRead.model_validate(version, from_attributes=True)


@router.get(
    "/document-versions/{version_id}/download",
    summary="Скачать файл версии ГОСТ-документа",
)
async def download_document_version(
    version_id: UUID,
    service: DocumentVersionServiceDep,
) -> StreamingResponse:
    try:
        version, data = await service.download(version_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    except StorageObjectNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Файл версии {version_id} не найден в хранилище",
        ) from err
    except StorageError as err:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Хранилище файлов недоступно",
        ) from err

    return StreamingResponse(
        _stream_bytes(data),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(version.file_name)}"
            ),
        },
    )


@router.patch(
    "/documents/{document_id}/versions/{version_id}/set-current",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Сделать версию текущей",
)
async def set_current_document_version(
    document_id: UUID,
    version_id: UUID,
    service: DocumentVersionServiceDep,
) -> None:
    # ВАЖНО: PATCH, не POST — изменение состояния
    try:
        await service.set_current(document_id, version_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err


@router.delete(
    "/document-versions/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить версию ГОСТ-документа",
)
async def delete_document_version(
    version_id: UUID,
    service: DocumentVersionServiceDep,
) -> None:
    try:
        deleted = await service.delete(version_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DocumentVersion {version_id} not found",
        )


# ---------- Helpers ----------


async def _stream_bytes(data: bytes) -> AsyncIterator[bytes]:
    """Отдать байты порциями, не загружая их повторно в память."""
    for offset in range(0, len(data), _CHUNK_SIZE):
        yield data[offset : offset + _CHUNK_SIZE]
