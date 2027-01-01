"""CDE-tracker API: ручной запуск синхронизации и журнал (задача 3.3).

Роутер под существующими `AUTH_GUARDED` (JWT + изоляция проекта по
`project_id`) и `ROLE_GUARD` (ролевая матрица): наблюдатель читает журнал,
но не запускает синхронизацию (POST → `CREATE` → 403 для `OBSERVER`).
"""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    DbSession,
    SettingsDep,
)
from backend.src.adapters.db.repositories.cde_repository import SqlAlchemyCdeRepository
from backend.src.application.cde_scheduler import build_cde_adapter
from backend.src.application.dto.cde import (
    CdeCategoryUpdateRequest,
    CdePlanDueDatesUpdateRequest,
)
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter
from backend.src.domain.services.cde_analytics_service import CdeAnalyticsService
from backend.src.domain.services.cde_export_service import (
    CdeExportService,
    ExportError,
)
from backend.src.domain.services.cde_plan_service import (
    CdePlanFilters,
    CdePlanService,
    PlanUploadError,
)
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


def get_cde_plan_service() -> CdePlanService:
    """Сервис плана выдачи комплектов (этап 7)."""
    return CdePlanService()


def get_cde_export_service() -> CdeExportService:
    """Сервис экспорта отчётов Excel/PDF (этап 8)."""
    return CdeExportService()


def get_plan_filters(
    discipline: Annotated[list[str] | None, Query()] = None,
    section: Annotated[list[str] | None, Query()] = None,
    location: Annotated[list[str] | None, Query()] = None,
    complex: Annotated[list[str] | None, Query()] = None,
    marka: str = Query(default=""),
    kit_status: Annotated[list[str] | None, Query()] = None,
    only_dated: bool = Query(default=False),
) -> CdePlanFilters:
    """Фильтры плана выдачи (стандартный каскад + статус комплекта)."""
    return CdePlanFilters(
        disciplines=tuple(discipline or ()),
        sections=tuple(section or ()),
        locations=tuple(location or ()),
        complexes=tuple(complex or ()),
        marka=marka,
        kit_statuses=tuple(kit_status or ()),
        only_dated=bool(only_dated),
    )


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
CdePlanServiceDep = Annotated[CdePlanService, Depends(get_cde_plan_service)]
CdePlanFiltersDep = Annotated[CdePlanFilters, Depends(get_plan_filters)]
CdeExportServiceDep = Annotated[CdeExportService, Depends(get_cde_export_service)]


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


# ---------- План выдачи комплектов (этап 7) ----------


def _user_label(current_user) -> str:
    return (
        getattr(current_user, "email", None)
        or getattr(current_user, "name", None)
        or str(getattr(current_user, "id", ""))
    )


def _xlsx_stream(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(
        iter([data]),
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(filename)}"
            ),
        },
    )


@router.get(
    "/projects/{project_id}/plan/overview",
    summary="План выдачи: общая таблица комплектов и числа бубликов",
)
async def plan_overview(
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    filters: CdePlanFiltersDep,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> dict:
    return await service.overview(
        repo, filters, date_from=date_from, date_to=date_to
    )


@router.get(
    "/projects/{project_id}/plan/sheets",
    summary="План выдачи: детальный план по листам комплекта за период",
)
async def plan_sheets(
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    filters: CdePlanFiltersDep,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> dict:
    return await service.sheet_plan(
        repo, filters, date_from=date_from, date_to=date_to
    )


@router.get(
    "/projects/{project_id}/plan/export",
    summary="План выдачи: выгрузка детальной таблицы за период (Excel)",
)
async def plan_export(
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    filters: CdePlanFiltersDep,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> StreamingResponse:
    try:
        content, filename = await service.export_sheets(
            repo, filters, date_from=date_from, date_to=date_to
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return _xlsx_stream(content, filename)


@router.get(
    "/projects/{project_id}/plan/template",
    summary="План выдачи: скачать шаблон ведомости (kits или drawings)",
)
async def plan_template(
    service: CdePlanServiceDep,
    kind: Literal["kits", "drawings"] = Query(default="kits"),
) -> StreamingResponse:
    content, filename = service.template_bytes(kind)
    return _xlsx_stream(content, filename)


@router.post(
    "/projects/{project_id}/plan/upload/kits",
    summary="План выдачи: загрузить ведомость основных комплектов",
)
async def plan_upload_kits(
    project_id: UUID,  # noqa: ARG001 — используется зависимостью репозитория
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    current_user: CurrentUserDep,
    files: Annotated[list[UploadFile], File(description="Ведомости .xlsx")],
    replace: bool = Form(default=False),
) -> dict:
    payload = [(f.filename or "file.xlsx", await f.read()) for f in files]
    try:
        return await service.upload_kits(
            repo, payload, replace=replace, user=_user_label(current_user)
        )
    except PlanUploadError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err


@router.post(
    "/projects/{project_id}/plan/upload/drawings",
    summary="План выдачи: загрузить ведомости чертежей комплектов",
)
async def plan_upload_drawings(
    project_id: UUID,  # noqa: ARG001 — используется зависимостью репозитория
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    current_user: CurrentUserDep,
    files: Annotated[list[UploadFile], File(description="Ведомости .xlsx")],
    default_kit: str = Form(default=""),
) -> dict:
    payload = [(f.filename or "file.xlsx", await f.read()) for f in files]
    try:
        return await service.upload_drawings(
            repo,
            payload,
            default_kit=default_kit,
            user=_user_label(current_user),
        )
    except PlanUploadError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err


@router.patch(
    "/projects/{project_id}/plan/due-dates",
    summary="План выдачи: сохранить сроки готовности комплектов",
)
async def plan_update_due_dates(
    payload: CdePlanDueDatesUpdateRequest,
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    current_user: CurrentUserDep,
) -> dict:
    try:
        return await service.update_due_dates(
            repo, payload.changes, user=_user_label(current_user)
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err


@router.delete(
    "/projects/{project_id}/plan",
    summary="План выдачи: очистить план (комплекты и чертежи)",
)
async def plan_clear(
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    current_user: CurrentUserDep,
) -> dict:
    await service.clear_plan(repo, user=_user_label(current_user))
    return {"cleared": True}


@router.get(
    "/projects/{project_id}/plan/upload-log",
    summary="План выдачи: журнал загрузок ведомостей",
)
async def plan_upload_log(
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    limit: int = Query(default=30, ge=1, le=200),
) -> dict:
    return await service.upload_log(repo, limit=limit)


@router.post(
    "/projects/{project_id}/plan/update-statuses",
    summary="План выдачи: «Обновить статусы» во внешнем Excel",
)
async def plan_update_statuses(
    project_id: UUID,  # noqa: ARG001 — используется зависимостью репозитория
    repo: CdeRepositoryDep,
    service: CdePlanServiceDep,
    file: UploadFile = File(description="Внешний Excel с перечнем комплектов"),
) -> StreamingResponse:
    data = await file.read()
    try:
        content, meta = await service.update_external_statuses(
            repo, data, filename=file.filename or "file.xlsx"
        )
    except PlanUploadError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    resp = _xlsx_stream(content, meta["filename"])
    resp.headers["X-Cde-Plan-Summary"] = str(meta["summary"]["rows"])
    return resp


# ---------- Экспорт отчётов Excel/PDF (этап 8) ----------


def _binary_stream(data: bytes, media_type: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        iter([data]),
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(filename)}"
            ),
        },
    )


async def _run_export(coro) -> StreamingResponse:
    """Обёртка экспорта: ошибки генерации → 400 с диагностикой (без traceback)."""
    try:
        content, media_type, filename = await coro
    except ExportError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return _binary_stream(content, media_type, filename)


@router.get(
    "/projects/{project_id}/export/comments",
    summary="Экспорт замечаний по фильтрам (Excel/PDF)",
)
async def export_comments(
    repo: CdeRepositoryDep,
    service: CdeExportServiceDep,
    filters: CdeFiltersDep,
    fmt: Literal["xlsx", "pdf"] = Query(default="xlsx"),
    limit: int = Query(default=20000, ge=1, le=100000),
) -> StreamingResponse:
    return await _run_export(
        service.export_comments_async(repo, filters, fmt, limit=limit)
    )


@router.get(
    "/projects/{project_id}/export/summary",
    summary="Экспорт сводки (по дисциплинам/комплектам) в Excel/PDF",
)
async def export_summary(
    repo: CdeRepositoryDep,
    service: CdeExportServiceDep,
    filters: CdeFiltersDep,
    kind: Literal["discipline", "complex"] = Query(default="discipline"),
    fmt: Literal["xlsx", "pdf"] = Query(default="xlsx"),
) -> StreamingResponse:
    return await _run_export(
        service.export_summary_async(repo, kind, fmt, filters)
    )


@router.get(
    "/projects/{project_id}/export/analytics",
    summary="Экспорт аналитики (авторы/динамика/топ просрочек) в Excel/PDF",
)
async def export_analytics(
    repo: CdeRepositoryDep,
    service: CdeExportServiceDep,
    filters: CdeFiltersDep,
    kind: Literal["authors", "dynamics", "lagging"] = Query(default="authors"),
    fmt: Literal["xlsx", "pdf"] = Query(default="xlsx"),
) -> StreamingResponse:
    return await _run_export(
        service.export_analytics_async(repo, filters, kind, fmt)
    )


@router.get(
    "/projects/{project_id}/export/report",
    summary="Экспорт форматированного XLSX-отчёта (гиперссылки, категории)",
)
async def export_formatted_report(
    repo: CdeRepositoryDep,
    service: CdeExportServiceDep,
    kind: Literal["discipline", "all"] = Query(default="all"),
    discipline: str = Query(default=""),
) -> StreamingResponse:
    """XLSX через `xlsx_builder`: по дисциплине или общая сводка."""
    try:
        sheets = [s.as_dict() for s in await repo.load_sheets()]
        comments = [c.as_dict() for c in await repo.load_comments()]
        kits = [k.as_dict() for k in await repo.load_kits()]
        if not sheets and not comments and not kits:
            raise ExportError(
                "Нет данных для формирования отчёта: проект пуст"
            )
        if kind == "discipline" and discipline:
            code = discipline.strip()
            codes = {c.get("discipline") for c in kits}
            if code not in codes and code != "ГИС":
                raise ExportError(
                    f"Дисциплина «{code}» не найдена среди комплектов проекта"
                )
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cde_export_") as tmp:
            paths = service.build_formatted_xlsx(
                sheets, comments, kits, output_dir=tmp
            )
            if not paths:
                raise ExportError(
                    "Нет данных для формирования отчёта: не найден ни один комплект"
                )
            if kind == "discipline" and discipline:
                code = discipline.strip()
                chosen = [p for p in paths if code in p.name]
                target = chosen[0] if chosen else paths[0]
            else:
                summary = [p for p in paths if "Сводка" in p.name]
                target = summary[0] if summary else paths[-1]
            content = target.read_bytes()
            filename = target.name
    except ExportError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    return _binary_stream(
        content,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename,
    )
