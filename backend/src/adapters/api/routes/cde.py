"""CDE-tracker API: ручной запуск синхронизации и журнал (задача 3.3).

Роутер под существующими `AUTH_GUARDED` (JWT + изоляция проекта по
`project_id`) и `ROLE_GUARD` (ролевая матрица): наблюдатель читает журнал,
но не запускает синхронизацию (POST → `CREATE` → 403 для `OBSERVER`).
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import DbSession, SettingsDep
from backend.src.adapters.db.repositories.cde_repository import SqlAlchemyCdeRepository
from backend.src.application.cde_scheduler import build_cde_adapter
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter
from backend.src.domain.services.cde_sync_service import CdeSyncService

router = APIRouter(
    prefix="/api/cde",
    tags=["cde"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


def get_cde_repository(session: DbSession, project_id: UUID) -> CdeRepository:
    """Репозиторий CDE-tracker, привязанный к проекту из пути."""
    return SqlAlchemyCdeRepository(session, project_id)


def get_cde_adapter(app_settings: SettingsDep) -> SourceAdapter | None:
    """Адаптер активного источника по настройкам (None — не настроен)."""
    return build_cde_adapter(app_settings)


CdeRepositoryDep = Annotated[CdeRepository, Depends(get_cde_repository)]
CdeSourceAdapterDep = Annotated[SourceAdapter | None, Depends(get_cde_adapter)]


def _entry_json(entry: dict) -> dict:
    out = dict(entry)
    for key in ("started_at", "finished_at"):
        value = out.get(key)
        if hasattr(value, "isoformat"):
            out[key] = value.isoformat()
    return out


@router.get("/meta", summary="Доступность CDE-tracker (флаги и источник)")
async def get_meta(app_settings: SettingsDep) -> dict:
    """Флаги CDE-tracker для UI (без данных проекта и без сети)."""
    adapter = build_cde_adapter(app_settings)
    return {
        "enabled": bool(app_settings.CDE_ENABLED),
        "source": app_settings.CDE_SOURCE,
        "ready": adapter is not None,
        "sync_enabled": bool(app_settings.CDE_SYNC_ENABLED),
    }


@router.post(
    "/projects/{project_id}/sync",
    summary="Запустить синхронизацию CDE-tracker вручную",
)
async def run_sync(
    project_id: UUID,  # noqa: ARG001 — параметр пути, используется зависимостью
    repo: CdeRepositoryDep,
    adapter: CdeSourceAdapterDep,
    mode: Literal["incremental", "full"] = Query(default="incremental"),
) -> dict:
    """Внеочередная синхронизация проекта; итог фиксируется в `cde_sync_log`."""
    if adapter is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CDE-tracker не настроен или выключен",
        )
    entry = await CdeSyncService(repo, adapter).run(mode=mode)
    return _entry_json(entry)


@router.get(
    "/projects/{project_id}/sync/log",
    summary="Журнал синхронизаций CDE-tracker проекта",
)
async def get_sync_log(
    repo: CdeRepositoryDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    items = await repo.list_sync_log(limit=limit)
    return {"items": [_entry_json(x) for x in items]}
