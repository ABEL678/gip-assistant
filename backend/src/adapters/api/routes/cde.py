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
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    DbSession,
    SettingsDep,
)
from backend.src.adapters.db.repositories.cde_repository import SqlAlchemyCdeRepository
from backend.src.application.cde_scheduler import build_cde_adapter
from backend.src.application.dto.cde import CdeCategoryUpdateRequest
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter
from backend.src.domain.services.cde_analytics_service import CdeAnalyticsService
from backend.src.domain.services.cde_query_service import (
    CdeCatalogQueryService,
    CdeCommentFilters,
)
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


def get_cde_query_service() -> CdeCatalogQueryService:
    """Сервис запросов реестра CDE-tracker (единый DataCatalogService)."""
    return CdeCatalogQueryService()


def get_cde_analytics_service() -> CdeAnalyticsService:
    """Сервис аналитики CDE-tracker (сводка, динамика, авторы, сроки)."""
    return CdeAnalyticsService()


def get_cde_filters(
    discipline: Annotated[list[str] | None, Query()] = None,
    section: Annotated[list[str] | None, Query()] = None,
    location: Annotated[list[str] | None, Query()] = None,
    complex: Annotated[list[str] | None, Query()] = None,
    marka: str = Query(default=""),
    status_filter: Annotated[list[str] | None, Query(alias="status")] = None,
    sheet_group: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
    q: str = Query(default=""),
) -> CdeCommentFilters:
    """Единый фильтр-бар CDE-tracker (каскад + статусы + поиск)."""
    return CdeCommentFilters(
        disciplines=tuple(discipline or ()),
        sections=tuple(section or ()),
        locations=tuple(location or ()),
        complexes=tuple(complex or ()),
        marka=marka,
        remark_statuses=tuple(status_filter or ()),
        sheet_groups=tuple(sheet_group or ()),
        categories=tuple(category or ()),
        q=q,
    )


CdeRepositoryDep = Annotated[CdeRepository, Depends(get_cde_repository)]
CdeSourceAdapterDep = Annotated[SourceAdapter | None, Depends(get_cde_adapter)]
CdeQueryServiceDep = Annotated[CdeCatalogQueryService, Depends(get_cde_query_service)]
CdeAnalyticsServiceDep = Annotated[
    CdeAnalyticsService, Depends(get_cde_analytics_service)
]
CdeFiltersDep = Annotated[CdeCommentFilters, Depends(get_cde_filters)]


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


@router.get(
    "/projects/{project_id}/comments",
    summary="Реестр замечаний CDE-tracker (фильтры + серверная пагинация)",
)
async def list_comments(
    repo: CdeRepositoryDep,
    service: CdeQueryServiceDep,
    filters: CdeFiltersDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    sort: str = Query(default="id"),
    order: Literal["asc", "desc"] = Query(default="asc"),
) -> dict:
    """Отфильтрованная страница реестра замечаний проекта."""
    return await service.list_comments(
        repo, filters, page=page, page_size=page_size, sort=sort, order=order
    )


@router.get(
    "/projects/{project_id}/filters",
    summary="Справочники каскада фильтров и статусов CDE-tracker",
)
async def get_filter_options(
    repo: CdeRepositoryDep, service: CdeQueryServiceDep
) -> dict:
    return await service.filter_options(repo)


async def _load_snapshot(repo: CdeRepository) -> tuple[list[dict], list[dict]]:
    """Срез данных проекта для аналитики (листы + замечания, dict-форма)."""
    sheets = await repo.load_sheets()
    comments = await repo.load_comments()
    return [s.as_dict() for s in sheets], [c.as_dict() for c in comments]


@router.get(
    "/projects/{project_id}/analytics/summary",
    summary="Сводка по проекту CDE-tracker (5 секций)",
)
async def analytics_summary(
    repo: CdeRepositoryDep, service: CdeAnalyticsServiceDep, filters: CdeFiltersDep
) -> dict:
    sheets, comments = await _load_snapshot(repo)
    return service.summary(sheets, comments, filters)


@router.get(
    "/projects/{project_id}/analytics/dynamics",
    summary="Динамика замечаний по месяцам (поступление/ответ/закрытие)",
)
async def analytics_dynamics(
    repo: CdeRepositoryDep,
    service: CdeAnalyticsServiceDep,
    filters: CdeFiltersDep,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> dict:
    sheets, comments = await _load_snapshot(repo)
    return service.dynamics(sheets, comments, filters, date_from=date_from, date_to=date_to)


@router.get(
    "/projects/{project_id}/analytics/authors",
    summary="Авторы замечаний: ТОП с фильтрацией",
)
async def analytics_authors(
    repo: CdeRepositoryDep,
    service: CdeAnalyticsServiceDep,
    filters: CdeFiltersDep,
    limit: int = Query(default=30, ge=1, le=200),
) -> dict:
    sheets, comments = await _load_snapshot(repo)
    return service.authors(sheets, comments, filters, limit=limit)


@router.get(
    "/projects/{project_id}/analytics/deadlines",
    summary="Сроки ответов и группы статусов листов",
)
async def analytics_deadlines(
    repo: CdeRepositoryDep, service: CdeAnalyticsServiceDep, filters: CdeFiltersDep
) -> dict:
    sheets, comments = await _load_snapshot(repo)
    return service.deadlines(sheets, comments, filters)


@router.patch(
    "/projects/{project_id}/comments/{comment_id}/category",
    summary="Назначить категорию замечанию (optimistic locking)",
)
async def update_comment_category(
    project_id: UUID,  # noqa: ARG001 — используется зависимостью репозитория
    comment_id: int,
    payload: CdeCategoryUpdateRequest,
    repo: CdeRepositoryDep,
    current_user: CurrentUserDep,
) -> dict:
    """Сменить категорию; чужая более свежая правка → 409 (без перезаписи)."""
    user = (
        getattr(current_user, "email", None)
        or getattr(current_user, "name", None)
        or str(getattr(current_user, "id", ""))
    )
    updated = await repo.update_category(
        comment_id, payload.category, user, payload.version
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Конфликт версий: замечание изменено другим пользователем. "
                "Перезагрузите актуальное значение."
            ),
        )
    return {
        "comment_id": comment_id,
        "category": payload.category,
        "category_version": payload.version + 1,
        "category_user": user,
    }
