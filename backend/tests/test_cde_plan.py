"""Тесты «План выдачи комплектов» (этап 7, change cde-tracker).

Покрывают: 7.1 загрузка ведомостей (шаблоны, невалидный файл, журнал),
7.2 общая таблица и статусы комплектов + сохранение срока готовности,
7.3 числа бубликов «всего/план», 7.4 правило даты позиции и выгрузка
периода, а также «Обновить статусы» во внешнем Excel (7.5).
"""

from __future__ import annotations

import io
import uuid

import httpx
import openpyxl
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.routes.cde import (
    get_cde_repository,
    router,
)
from backend.src.domain.cde.entities import CdeKitRow, CdeSheetRow
from backend.src.domain.cde.vitro_core.plan_core import position_date
from backend.src.domain.cde.vitro_core.plan_xlsx import (
    build_drawings_template,
    build_kits_template,
    parse_drawings_workbook,
    parse_kits_workbook,
)
from backend.src.domain.services.cde_plan_service import (
    CdePlanFilters,
    CdePlanService,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import apply_auth_overrides, make_actor
from backend.tests.test_cde_api import _FakeRepo

PROJECT_ID = uuid.uuid4()

KIT_LOADED = "АТ-РД-КЖ1-1-00"
KIT_PARTIAL = "АТ-РД-КЖ2-1-00"
KIT_PLAN = "АТ-РД-КЖ3-1-00"
KIT_VITRO_ONLY = "АТ-РД-КЖ4-1-00"


def _build_app(user_role: UserRole = UserRole.GIP, repo=None) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    apply_auth_overrides(app, make_actor(user_role))
    app.dependency_overrides[get_cde_repository] = lambda: repo or _FakeRepo()
    return app


def _xlsx_bytes(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Лист1"
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _seeded_repo() -> _FakeRepo:
    repo = _FakeRepo()
    repo.plan_kits = [
        {
            "code": KIT_LOADED,
            "name": "Конструкции корпуса 1",
            "discipline": "02_КР",
            "section": "Секция 1",
            "plan_status": "В работе",
            "due_date": "2026-12-01",
            "due_comment": "",
            "updated_at": "",
            "updated_by": "",
        },
        {
            "code": KIT_PARTIAL,
            "name": "Отопление корпуса 2",
            "discipline": "03_ОВ",
            "section": "Секция 2",
            "plan_status": "План",
            "due_date": None,
            "due_comment": "",
            "updated_at": "",
            "updated_by": "",
        },
        {
            "code": KIT_PLAN,
            "name": "Водоснабжение корпуса 3",
            "discipline": "04_ВК",
            "section": "Секция 3",
            "plan_status": "План",
            "due_date": None,
            "due_comment": "",
            "updated_at": "",
            "updated_by": "",
        },
    ]
    repo.plan_drawings = [
        {
            "id": 1,
            "kit_code": KIT_LOADED,
            "sheet_no": "1",
            "title": "Общие данные",
            "discipline": "02_КР",
            "section": "Секция 1",
            "qty": 1,
            "planned_date": None,
            "source": "excel",
            "source_file": "",
        },
        {
            "id": 2,
            "kit_code": KIT_LOADED,
            "sheet_no": "2",
            "title": "Фундаментная плита",
            "discipline": "02_КР",
            "section": "Секция 1",
            "qty": 1,
            "planned_date": "2027-01-15",
            "source": "excel",
            "source_file": "",
        },
        {
            "id": 3,
            "kit_code": KIT_PARTIAL,
            "sheet_no": "",
            "title": "Шапка комплекта",
            "discipline": "03_ОВ",
            "section": "Секция 2",
            "qty": 3,
            "planned_date": None,
            "source": "excel",
            "source_file": "",
        },
    ]
    repo.sheets = [
        CdeSheetRow(
            id=1,
            leaf="АТ-РД-КЖ1-1-00-1.pdf",
            complex=KIT_LOADED,
            sheet_number="1",
            name="Общие данные",
            status="A",
            status_date="2026-01-10",
            revision="1.0",
            discipline="02_КР",
            section="Секция 1",
        ),
        CdeSheetRow(
            id=2,
            leaf="АТ-РД-КЖ1-1-00-2.pdf",
            complex=KIT_LOADED,
            sheet_number="2",
            name="Фундаментная плита",
            status="B",
            status_date="2026-02-01",
            revision="4.0",
            discipline="02_КР",
            section="Секция 1",
        ),
        CdeSheetRow(
            id=3,
            leaf="АТ-РД-КЖ2-1-00-1.pdf",
            complex=KIT_PARTIAL,
            sheet_number="1",
            name="План труб",
            status="B",
            status_date="2026-02-05",
            revision="2.0",
            discipline="03_ОВ",
            section="Секция 2",
        ),
        CdeSheetRow(
            id=4,
            leaf="АТ-РД-КЖ4-1-00-1.pdf",
            complex=KIT_VITRO_ONLY,
            sheet_number="1",
            name="Лист только в Витро",
            status="A",
            status_date="2026-02-10",
            revision="1.0",
            discipline="05_ЭС",
            section="Секция 4",
        ),
    ]
    repo.kits = [
        CdeKitRow(code=KIT_VITRO_ONLY, name="Только в Витро", discipline="05_ЭС")
    ]
    return repo


# ---------------------------------------------------------------------------
#  7.1 Загрузка ведомостей: шаблоны и невалидный файл
# ---------------------------------------------------------------------------


def test_kits_template_columns_recognized() -> None:
    rows, warnings = parse_kits_workbook(build_kits_template(), "kits.xlsx")
    assert warnings == [] or all("всего строк" in w for w in warnings)
    assert len(rows) == 2
    first = rows[0]
    # распознаны все колонки шаблона
    assert first["code"] == "АТ-РД-КЖ1-1-00"
    assert first["name"] == "Конструкции корпуса 1, секция 00"
    assert first["discipline"] == "02_КР"
    assert first["section"] == "Секция 00"
    assert first["plan_status"] == "В работе"
    assert first["due_date"] == "2026-12-15"


def test_drawings_template_columns_recognized() -> None:
    rows, warnings, kits = parse_drawings_workbook(
        build_drawings_template(), "drawings.xlsx"
    )
    assert all("распознано листов — 2" in w for w in warnings if "всего строк" in w)
    assert len(rows) == 2
    first = rows[0]
    assert first["kit_code"] == "АТ-РД-КЖ1-1-00"
    assert first["sheet_no"] == "10.01"
    assert first["title"] == "Общие данные"
    assert first["discipline"] == "02_КР"
    assert first["section"] == "Секция 00"
    assert first["qty"] == 1
    assert first["planned_date"] == "2026-12-15"
    assert kits == {"АТ-РД-КЖ1-1-00": ""}


@pytest.mark.asyncio
async def test_upload_kits_api_saves_and_logs() -> None:
    repo = _FakeRepo()
    app = _build_app(repo=repo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            f"/api/cde/projects/{PROJECT_ID}/plan/upload/kits",
            files={"files": ("kits.xlsx", build_kits_template(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["saved"] == 2
    assert {k["code"] for k in repo.plan_kits} == {
        "АТ-РД-КЖ1-1-00",
        "АТ-РД-АР-2-00",
    }
    assert repo.plan_upload_log and repo.plan_upload_log[0]["kind"] == "kits"


@pytest.mark.asyncio
async def test_upload_kits_invalid_file_gives_clear_error_and_keeps_data() -> None:
    repo = _seeded_repo()
    before = list(repo.plan_kits)
    app = _build_app(repo=repo)
    bad = _xlsx_bytes([["Наименование"], ["Без шифра"]])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            f"/api/cde/projects/{PROJECT_ID}/plan/upload/kits",
            files={"files": ("bad.xlsx", bad, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert resp.status_code == 422, resp.text
    assert "не найдена колонка шифра" in resp.json()["detail"].lower()
    assert repo.plan_kits == before
    assert repo.plan_upload_log == []


@pytest.mark.asyncio
async def test_upload_drawings_skips_new_kits_and_replaces_existing() -> None:
    repo = _seeded_repo()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(
        ["Шифр комплекта", "Номер листа", "Наименование чертежа", "Плановая дата"]
    )
    ws.append([KIT_LOADED, "10", "Новый лист", "2027-02-01"])
    ws.append(["АТ-РД-НОВЫЙ-1-00", "1", "Комплекта нет в плане", None])
    buf = io.BytesIO()
    wb.save(buf)
    app = _build_app(repo=repo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            f"/api/cde/projects/{PROJECT_ID}/plan/upload/drawings",
            files={"files": ("drawings.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["saved"] == 1
    assert body["skipped_new_kits"] == 1
    # чертежи заменены только у комплекта из загруженной ведомости
    assert [
        d["sheet_no"] for d in repo.plan_drawings if d["kit_code"] == KIT_LOADED
    ] == ["10"]
    assert repo.plan_upload_log[0]["kind"] == "drawings"


# ---------------------------------------------------------------------------
#  7.2 Общая таблица, статусы, срок готовности
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_overview_statuses_and_totals() -> None:
    repo = _seeded_repo()
    service = CdePlanService()
    data = await service.overview(repo, CdePlanFilters())
    by_code = {r["code"]: r for r in data["items"] if r["kind"] == "kit"}
    assert by_code[KIT_LOADED]["status"] == "Загружен в Витро"
    assert by_code[KIT_PARTIAL]["status"] == "Загружается (частично)"
    assert by_code[KIT_PLAN]["status"] == "План (не загружен)"
    assert by_code[KIT_VITRO_ONLY]["status"] == "Только в Витро"
    assert by_code[KIT_LOADED]["sheets_vitro"] == 2
    assert by_code[KIT_LOADED]["sheets_plan"] == 2
    assert by_code[KIT_PARTIAL]["sheets_plan"] == 3

    totals = data["totals"]
    assert totals["kits_total"] == 4
    # in_vitro — листы в Витро есть (включая «частично» и «только в Витро»)
    assert totals["kits_loaded"] == 3
    assert totals["kits_plan"] == 1
    assert totals["sheets_vitro"] == 4
    assert totals["sheets_plan"] == 5
    assert totals["sheets_total"] == 5
    assert totals["sheets_remaining"] == 1
    assert totals["sheets_done"] == 4
    # сверка сумм таблицы с бубликами при одном и том же фильтре
    assert totals["sheets_vitro"] == sum(
        r["sheets_vitro"] for r in data["items"] if r["kind"] == "kit"
    )
    assert totals["sheets_plan"] == sum(
        r["sheets_plan"] for r in data["items"] if r["kind"] == "kit"
    )

    # фильтр по дисциплине меняет и таблицу, и бублики
    data2 = await service.overview(
        repo, CdePlanFilters(disciplines=("02_КР",))
    )
    assert data2["totals"]["kits_total"] == 1
    assert {r["code"] for r in data2["items"] if r["kind"] == "kit"} == {
        KIT_LOADED
    }
    # период применяется к таблице, но не к бубликам
    data3 = await service.overview(
        repo, CdePlanFilters(), date_from="2026-12-01", date_to="2026-12-31"
    )
    assert data3["totals"]["kits_total"] == 4
    kit_rows = [r for r in data3["items"] if r["kind"] == "kit"]
    assert [r["code"] for r in kit_rows] == [KIT_LOADED]


@pytest.mark.asyncio
async def test_due_date_patch_persists_and_visible() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.patch(
            f"/api/cde/projects/{PROJECT_ID}/plan/due-dates",
            json={"changes": {KIT_PLAN: "2027-03-01"}},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["updated"] == 1
        ov = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/plan/overview"
        )
    assert ov.status_code == 200
    by_code = {r["code"]: r for r in ov.json()["items"] if r["kind"] == "kit"}
    assert by_code[KIT_PLAN]["due_date"] == "2027-03-01"
    # «после перезагрузки» — значение в репозитории
    assert next(k for k in repo.plan_kits if k["code"] == KIT_PLAN)["due_date"] == "2027-03-01"


# ---------------------------------------------------------------------------
#  7.4 Правило даты позиции и выгрузка периода
# ---------------------------------------------------------------------------


def test_position_date_rule() -> None:
    assert position_date("2027-01-15", "2026-12-01") == "2027-01-15"
    assert position_date(None, "2026-12-01") == "2026-12-01"
    assert position_date("", "2026-12-01") == "2026-12-01"
    assert position_date(None, None) is None


@pytest.mark.asyncio
async def test_sheet_plan_period_uses_drawing_date_or_kit_due() -> None:
    repo = _seeded_repo()
    service = CdePlanService()
    data = await service.sheet_plan(
        repo,
        CdePlanFilters(),
        date_from="2026-12-01",
        date_to="2026-12-31",
    )
    assert data["period_label"] == "01.12.2026 — 31.12.2026"
    nums = [i["Номер листа"] for i in data["items"]]
    # лист 1 не имеет плановой даты → дата = срок готовности комплекта 2026-12-01
    assert nums == ["1"]
    # лист 2 имеет плановую дату 2027-01-15 → в декабрьский период не входит
    jan = await service.sheet_plan(
        repo,
        CdePlanFilters(),
        date_from="2027-01-01",
        date_to="2027-01-31",
    )
    assert [i["Номер листа"] for i in jan["items"]] == ["2"]


@pytest.mark.asyncio
async def test_export_returns_xlsx_with_sheets() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/plan/export",
            params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
        )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats"
    )
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    assert "Листы" in wb.sheetnames
    assert "Параметры выгрузки" in wb.sheetnames
    ws = wb["Листы"]
    # колонки: Дисциплина | Раздел | Комплект(ы) | Номер листа | ...
    assert ws.cell(row=2, column=3).value == KIT_LOADED
    assert ws.cell(row=2, column=4).value == "1"


# ---------------------------------------------------------------------------
#  7.5 «Обновить статусы» во внешнем Excel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_statuses_appends_kit_columns() -> None:
    repo = _seeded_repo()
    src = _xlsx_bytes(
        [
            ["Шифр РД", "Наименование"],
            [KIT_LOADED, "Комплект КЖ1"],
            ["АТ-РД-КЖ9-9-99", "Нет в Витро"],
        ]
    )
    service = CdePlanService()
    out, meta = await service.update_external_statuses(repo, src, "перечень.xlsx")
    assert meta["summary"]["sheet_name"] == "Лист1"
    assert meta["summary"]["rows"] == 2
    assert meta["summary"]["unmatched"] == ["АТ-РД-КЖ9-9-99"]
    wb = openpyxl.load_workbook(io.BytesIO(out))
    ws = wb["Лист1"]
    # исходник — 2 колонки (A, B); kit-колонки добавляются справа: C, D, E.
    # Шапка сдвинута на строку вниз, полоса даты сверху (строка 1).
    assert ws["A2"].value == "Шифр РД"
    assert ws["C2"].value == "Статус комплекта"
    assert ws["D2"].value == "Ревизия комплекта"
    assert ws["E2"].value == "Дата ревизии"
    # KIT_LOADED: листы A и B → «худший» B; ревизия 4.0 (числовое max); дата 01.02.2026
    assert ws["C3"].value == "B"
    assert ws["D3"].value == "4.0"
    assert ws["E3"].value == "01.02.2026"
    assert ws["C4"].value == "План (не загружен)"
    assert ws["D4"].value in ("", None)
    assert meta["filename"] == "перечень статусы.xlsx"


@pytest.mark.asyncio
async def test_observer_cannot_upload_plan_but_can_read() -> None:
    repo = _seeded_repo()
    app = _build_app(UserRole.OBSERVER, repo=repo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        read = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/plan/overview"
        )
        assert read.status_code == 200
        write = await client.post(
            f"/api/cde/projects/{PROJECT_ID}/plan/upload/kits",
            files={"files": ("kits.xlsx", build_kits_template(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert write.status_code == 403
