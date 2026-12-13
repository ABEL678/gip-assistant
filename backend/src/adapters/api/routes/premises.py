"""Роуты для вводных (Premise).

POST   /api/projects/{id}/premises                — создать вводную
GET    /api/projects/{id}/premises                — список вводных проекта
GET    /api/premises/{id}                         — вводная по ID
PATCH  /api/premises/{id}                         — обновить вводную
POST   /api/premises/{id}/acknowledge             — ознакомление с изменением
DELETE /api/premises/{id}                         — удалить вводную
"""

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    PremiseServiceDep,
    StoragePortDep,
)
from backend.src.application.dto.premise import (
    PremiseCreate,
    PremiseRead,
    PremiseUpdate,
)
from backend.src.domain.ports.storage_port import (
    StorageError,
    StorageObjectNotFoundError,
    StoragePort,
)
from backend.src.domain.value_objects.enums import PremiseCategory

logger = logging.getLogger(__name__)

# Лимит размера файла-исходника: 50 МБ (как было в роуте до перевода на StoragePort).
_MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024
_CHUNK_SIZE = 64 * 1024

router = APIRouter(
    prefix="/api",
    tags=["premises"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


def build_premise_object_key(project_id: UUID, file_name: str) -> str:
    """Ключ объекта-исходника: `premises/{project_id}/{uuid}_{имя}`."""
    return f"premises/{project_id}/{uuid4()}_{file_name}"


async def _stream_bytes(data: bytes) -> AsyncIterator[bytes]:
    """Отдать байты порциями, не загружая их повторно в память."""
    for offset in range(0, len(data), _CHUNK_SIZE):
        yield data[offset : offset + _CHUNK_SIZE]


async def _discard_object(storage: StoragePort, key: str) -> None:
    """Best-effort удаление осиротевшего объекта (ошибка хранилища не маскирует исходную)."""
    try:
        await storage.delete(key)
    except StorageError:
        logger.warning("premise_storage_cleanup_failed key=%s", key)


@router.post(
    "/projects/{project_id}/premises",
    response_model=PremiseRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать вводную в проекте",
)
async def create_premise(
    project_id: UUID,
    payload: PremiseCreate,
    service: PremiseServiceDep,
) -> PremiseRead:
    try:
        created = await service.create(
            project_id=project_id,
            category=payload.category,
            name=payload.name,
            source=payload.source,
            date=payload.date,
            actual=payload.actual,
            mandatory=payload.mandatory,
            link=payload.link,
            valid_until=payload.valid_until,
            data=payload.data,
            schema=payload.schema_,
            source_document_id=payload.source_document_id,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return PremiseRead.model_validate(created, from_attributes=True)


@router.get(
    "/projects/{project_id}/premises",
    response_model=list[PremiseRead],
    summary="Список вводных проекта",
)
async def list_premises(
    project_id: UUID,
    service: PremiseServiceDep,
) -> list[PremiseRead]:
    premises = await service.list_by_project(project_id)
    return [PremiseRead.model_validate(p, from_attributes=True) for p in premises]


@router.get(
    "/premises/{premise_id}",
    response_model=PremiseRead,
    summary="Вводная по ID",
)
async def get_premise(
    premise_id: UUID,
    service: PremiseServiceDep,
) -> PremiseRead:
    premise = await service.get(premise_id)
    if premise is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Premise {premise_id} not found",
        )
    return PremiseRead.model_validate(premise, from_attributes=True)


@router.patch(
    "/premises/{premise_id}",
    response_model=PremiseRead,
    summary="Обновить вводную",
)
async def update_premise(
    premise_id: UUID,
    payload: PremiseUpdate,
    service: PremiseServiceDep,
) -> PremiseRead:
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    # Преобразуем schema_ обратно в schema для сервиса
    if "schema_" in data:
        data["schema"] = data.pop("schema_")
    try:
        updated = await service.update(premise_id, **data)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Premise {premise_id} not found",
        )
    return PremiseRead.model_validate(updated, from_attributes=True)


@router.post(
    "/premises/{premise_id}/acknowledge",
    response_model=PremiseRead,
    summary="Отметить изменение вводной как доведённое до исполнителя",
)
async def acknowledge_premise_change(
    premise_id: UUID,
    service: PremiseServiceDep,
    current_user: CurrentUserDep,
) -> PremiseRead:
    """Ознакомление с изменением доказательства (DOMAIN.md §4.4.1).

    Ставит `Premise.notified = true` и снимает сигнал «изменено молча» с
    вердиктов зависимых целей: `changed_silently` → `requires_check`.
    Идемпотентно; сигнал снимается только когда ознакомление покрывает все
    вводные цели. Право — общее право записи в проект (`POST`). Кто и когда
    ознакомился, видно в журнале действий (`AgentLog`).
    """
    try:
        updated = await service.acknowledge_change(
            premise_id,
            actor_user_id=current_user.id,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return PremiseRead.model_validate(updated, from_attributes=True)


@router.delete(
    "/premises/{premise_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить вводную",
)
async def delete_premise(
    premise_id: UUID,
    service: PremiseServiceDep,
) -> None:
    try:
        await service.delete(premise_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err


@router.post(
    "/projects/{project_id}/premises/upload",
    response_model=PremiseRead,
    status_code=status.HTTP_201_CREATED,
    summary="Загрузить файл-исходник",
)
async def upload_premise_file(
    project_id: UUID,
    service: PremiseServiceDep,
    storage: StoragePortDep,
    file: Annotated[UploadFile, File(description="Файл-исходник")],
    category: Annotated[PremiseCategory, Form()] = PremiseCategory.SOURCE_DATA,
    name: Annotated[str | None, Form()] = None,
) -> PremiseRead:
    # Байты — только в StoragePort (Спека 8.0 §0.3 п.10), в БД — ключ объекта.
    if file.size is not None and file.size > _MAX_FILE_SIZE_BYTES:
        raise HTTPException(400, "File too large (max 50 MB)")

    safe_name = Path(file.filename or "file").name
    content = await file.read()
    if len(content) > _MAX_FILE_SIZE_BYTES:
        raise HTTPException(400, "File too large (max 50 MB)")

    key = build_premise_object_key(project_id, safe_name)
    try:
        await storage.save(key, content, file.content_type)
    except StorageError as err:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Хранилище файлов недоступно",
        ) from err

    data = {
        "storage_key": key,
        "file_name": safe_name,
        "file_size": len(content),
        "mime_type": file.content_type,
    }

    try:
        created = await service.create(
            project_id=project_id,
            category=category,
            name=name or Path(safe_name).stem,
            data=data,
        )
    except ValueError as err:
        await _discard_object(storage, key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except Exception:
        # Метаданные не сохранены — не оставляем осиротевший объект.
        await _discard_object(storage, key)
        raise
    return PremiseRead.model_validate(created, from_attributes=True)


@router.get("/premises/{premise_id}/file", summary="Скачать файл-исходник")
async def download_premise_file(
    premise_id: UUID,
    service: PremiseServiceDep,
    storage: StoragePortDep,
) -> StreamingResponse:
    premise = await service.get(premise_id)
    if not premise:
        raise HTTPException(404, "Premise not found")

    data = premise.data or {}
    # Новые строки хранят ключ в `storage_key`; легаси — абсолютный путь в `file_path`
    # (локальный адаптер принимает абсолютный ключ как есть).
    key = data.get("storage_key") or data.get("file_path")
    if not key:
        raise HTTPException(404, "File not found")

    try:
        content = await storage.open(key)
    except StorageObjectNotFoundError as err:
        raise HTTPException(404, "File not found") from err
    except StorageError as err:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Хранилище файлов недоступно",
        ) from err

    file_name = str(data.get("file_name") or "file")
    media_type = str(data.get("mime_type") or "application/octet-stream")
    return StreamingResponse(
        _stream_bytes(content),
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(file_name)}"
            ),
        },
    )
