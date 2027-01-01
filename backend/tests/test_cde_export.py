"""Тесты экспорта CDE-tracker: Excel/PDF отчёты, фильтры, диагностика (этап 8)."""

from __future__ import annotations

import io
import uuid

import httpx
import openpyxl
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.routes.cde import (
    get_cde_export_service,
    get_cde_repository,
    router,
)
from backend.src.domain.cde.entities import CdeKitRow, CdeSheetRow
from backend.src.domain.cde.vitro_core.pdf_builder import ACTIVE_FONT
from backend.src.domain.services.cde_export_service import (
    CdeExportService,
    ExportError,
    build_pdf_bytes,
    df_to_xlsx,
)
from backend.src.domain.services.cde_query_service import CdeCommentFilters
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import apply_auth_overrides, make_actor
from backend.tests.test_cde_api import _FakeRepo

PROJECT_ID = uuid.uuid4()
KIT = "АТ-РД-КЖ1-1-00"
KIT2 = "АТ-РД-ОВ2-С-00"


def _repo() -> _FakeRepo:
    repo = _FakeRepo()
    repo.sheets = [
        CdeSheetRow(
            id=1,
            leaf="АТ-РД-КЖ1-1-00-1.pdf",
            complex=KIT,
            sheet_number="1",
            name="Общие данные",
            status="A",
            status_date="2026-01-10T10:00:00",
            revision="1.0",
            discipline="02_КР",
            section="Секция 1",
        ),
        CdeSheetRow(
            id=2,
            leaf="АТ-РД-КЖ1-1-00-2.pdf",
            complex=KIT,
            sheet_number="2",
            name="Фундамент",
            status="B",
            status_date="2026-02-01T10:00:00",
            revision="2.0",
            discipline="02_КР",
            section="Секция 1",
        ),
        CdeSheetRow(
            id=3,
            leaf="АТ-РД-ОВ2-С-00-1.pdf",
            complex=KIT2,
            sheet_number="1",
            name="Отопление",
            status="C",
            status_date="2026-02-05T10:00:00",
            revision="1.0",
            discipline="03_ОВ",
            section="Секция 2",
        ),
    ]
    repo.comments = _make_comments()
    repo.kits = [
        CdeKitRow(code=KIT, name="Конструкции", discipline="02_КР"),
        CdeKitRow(code=KIT2, name="Отопление", discipline="03_ОВ"),
    ]
    return repo


def _make_comments():
    from backend.src.domain.cde.entities import CdeCommentRow

    return [
        CdeCommentRow(
            id=101,
            doc_id=1,
            comment="Проверить узел крепления",
            status="Новое",
            author="Иванов",
            created="2026-01-11T09:00:00",
            fix_date=None,
            category=None,
        ),
        CdeCommentRow(
            id=102,
            doc_id=1,
            comment="Уточнить армирование",
            status="Принято в работу",
            author="Петров",
            created="2026-01-05T09:00:00",
            fix_date=None,
            category="Принято/корректное",
        ),
        CdeCommentRow(
            id=103,
            doc_id=3,
            comment="Добавить схему трубопроводов",
            status="Выполнено",
            author="Сидоров",
            created="2026-02-06T09:00:00",
            fix_date="2026-02-10T12:00:00",
            category="Формальное/нет влияния на СМР",
        ),
    ]


def _app(repo=None, role: UserRole = UserRole.GIP) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    apply_auth_overrides(app, make_actor(role))
    app.dependency_overrides[get_cde_repository] = lambda: repo or _repo()
    app.dependency_overrides[get_cde_export_service] = lambda: CdeExportService()
    return app


async def _get(app: FastAPI, url: str, params: dict | None = None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(url, params=params)


# ---------------------------------------------------------------------------
#  8.1 Excel-отчёты
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_export_comments_xlsx_filters_and_columns() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in resp.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    headers = [ws.cell(row=1, column=i).value for i in range(1, ws.max_column + 1)]
    for col in ("ID", "Комплект", "Замечание", "Статус", "Автор", "Категория"):
        assert col in headers
    assert ws.max_row == 4  # шапка + 3 замечания

    # фильтр по дисциплине меняет выгрузку
    resp2 = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx", "discipline": ["02_КР"]},
    )
    wb2 = openpyxl.load_workbook(io.BytesIO(resp2.content))
    ws2 = wb2.active
    assert ws2.max_row == 3  # шапка + 2 замечания КР
    kit_col = headers.index("Комплект") + 1
    assert {ws2.cell(row=r, column=kit_col).value for r in range(2, ws2.max_row + 1)} == {KIT}


@pytest.mark.asyncio
async def test_export_comments_search_filter() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx", "q": "армирование"},
    )
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    assert ws.max_row == 2
    headers = [ws.cell(row=1, column=i).value for i in range(1, ws.max_column + 1)]
    comment_col = headers.index("Замечание") + 1
    assert ws.cell(row=2, column=comment_col).value == "Уточнить армирование"


@pytest.mark.asyncio
async def test_export_summary_respects_filters() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/summary",
        {"kind": "discipline", "fmt": "xlsx", "discipline": ["02_КР"]},
    )
    assert resp.status_code == 200, resp.text
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    headers = [ws.cell(row=1, column=i).value for i in range(1, ws.max_column + 1)]
    code_col = headers.index("Код") + 1
    codes = {
        ws.cell(row=r, column=code_col).value
        for r in range(2, ws.max_row + 1)
    }
    assert codes == {"02_КР"}


@pytest.mark.asyncio
async def test_export_summary_discipline_and_complex() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/summary",
        {"kind": "discipline", "fmt": "xlsx"},
    )
    assert resp.status_code == 200, resp.text
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    headers = [ws.cell(row=1, column=i).value for i in range(1, ws.max_column + 1)]
    assert "Код" in headers and "Всего замечаний" in headers
    assert ws.max_row >= 3  # 2 дисциплины + шапка

    resp2 = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/summary",
        {"kind": "complex", "fmt": "xlsx"},
    )
    wb2 = openpyxl.load_workbook(io.BytesIO(resp2.content))
    ws2 = wb2.active
    headers2 = [ws2.cell(row=1, column=i).value for i in range(1, ws2.max_column + 1)]
    assert "Комплект" in headers2 and "Всего листов" in headers2


@pytest.mark.asyncio
async def test_export_analytics_authors_dynamics_lagging() -> None:
    for kind in ("authors", "dynamics", "lagging"):
        resp = await _get(
            _app(),
            f"/api/cde/projects/{PROJECT_ID}/export/analytics",
            {"kind": kind, "fmt": "xlsx"},
        )
        assert resp.status_code == 200, (kind, resp.text)
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        assert wb.active.max_column >= 1


# ---------------------------------------------------------------------------
#  8.2 PDF-отчёты и кириллица
# ---------------------------------------------------------------------------


def test_pdf_builder_font_is_cyrillic_capable() -> None:
    assert ACTIVE_FONT == "DejaVuSans"


@pytest.mark.asyncio
async def test_export_comments_pdf() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "pdf"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/pdf")
    assert resp.content.startswith(b"%PDF-")
    assert len(resp.content) > 2000
    # Кириллица в PDF через DejaVu Sans: шрифт встроен в документ
    assert b"DejaVuSans" in resp.content
    name = resp.headers["content-disposition"]
    assert "pdf" in name


def test_pdf_cyrillic_text_survives_without_mojibake() -> None:
    import pandas as pd

    df = pd.DataFrame(
        {
            "Комплект": [KIT],
            "Замечание": ["Проверить узел крепления — шифр АТ-РД-КЖ1"],
        }
    )
    pdf = build_pdf_bytes("Замечания", df, subtitle="Проверка кириллицы")
    assert pdf.startswith(b"%PDF-")
    assert b"DejaVuSans" in pdf
    # без кириллического шрифта reportlab бы поднял ошибку кодировки Helvetica
    assert len(pdf) > 2000


# ---------------------------------------------------------------------------
#  8.3 Отказоустойчивость: ошибки → 400 с диагностикой, без traceback
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_export_bad_format_422_from_fastapi() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "docx"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_export_limit_out_of_range() -> None:
    resp = await _get(
        _app(),
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx", "limit": 0},
    )
    assert resp.status_code == 422


def test_export_service_invalid_inputs_raise() -> None:
    svc = CdeExportService()
    sheets = [s.as_dict() for s in _repo().sheets]
    comments = [c.as_dict() for c in _repo().comments]
    with pytest.raises(ExportError):
        svc.export_comments(sheets, comments, CdeCommentFilters(), "docx")
    with pytest.raises(ExportError):
        svc.export_summary(sheets, comments, "unknown", "xlsx")
    with pytest.raises(ExportError):
        svc.export_analytics(sheets, comments, CdeCommentFilters(), "bad", "xlsx")
    with pytest.raises(ExportError):
        svc.comments_frame(sheets, comments, CdeCommentFilters(), limit=0)


@pytest.mark.asyncio
async def test_export_error_returns_400_with_message_not_traceback() -> None:
    """Падение генерации → 400 с понятным текстом, без traceback в ответе."""

    class _BrokenService(CdeExportService):
        async def export_comments_async(self, *args, **kwargs):
            raise ExportError("Некорректная комбинация фильтров: проверьте период")

    app = _app()
    app.dependency_overrides[get_cde_export_service] = lambda: _BrokenService()
    resp = await _get(
        app,
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx"},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "Некорректная комбинация фильтров" in detail
    assert "Traceback" not in detail
    assert "File " not in detail


@pytest.mark.asyncio
async def test_export_formatted_report_returns_xlsx() -> None:
    repo = _repo()
    resp = await _get(
        _app(repo),
        f"/api/cde/projects/{PROJECT_ID}/export/report",
        {"kind": "all"},
    )
    assert resp.status_code == 200, resp.text
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    assert "Сводка_по_дисциплинам" in wb.sheetnames
    assert "Сводка_по_комплектам" in wb.sheetnames

    # отчёт по одной дисциплине — книга с листами её комплектов
    resp2 = await _get(
        _app(repo),
        f"/api/cde/projects/{PROJECT_ID}/export/report",
        {"kind": "discipline", "discipline": "02_КР"},
    )
    assert resp2.status_code == 200, resp2.text
    wb2 = openpyxl.load_workbook(io.BytesIO(resp2.content))
    assert KIT in wb2.sheetnames


@pytest.mark.asyncio
async def test_export_formatted_report_empty_project_400() -> None:
    app = _app(_FakeRepo())
    resp = await _get(
        app,
        f"/api/cde/projects/{PROJECT_ID}/export/report",
        {"kind": "all"},
    )
    assert resp.status_code == 400
    assert "Нет данных" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_observer_can_download_export() -> None:
    app = _app(role=UserRole.OBSERVER)
    resp = await _get(
        app,
        f"/api/cde/projects/{PROJECT_ID}/export/comments",
        {"fmt": "xlsx"},
    )
    assert resp.status_code == 200, resp.text


def test_df_to_xlsx_basic() -> None:
    import pandas as pd

    data = df_to_xlsx(pd.DataFrame({"Шифр": [KIT], "Число": [3]}), "Тест")
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.active
    assert ws.title == "Тест"
    assert ws["A1"].value == "Шифр"
    assert ws["A2"].value == KIT
    assert ws.auto_filter.ref == "A1:B2"
