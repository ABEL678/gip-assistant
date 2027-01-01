"""Портированные регресс-тесты test_patch22_3 (61 проверка, openpyxl).

Оригинал: vitro-tracker/scripts/test_patch22_3.py. Проверяют фиксы 22.2/22.3:
снятие ListObject целевого листа, пересборку merge-диапазонов, полосу
даты над шапкой, автофильтр и сохранность содержимого.
"""

from __future__ import annotations

import io
import zipfile

import openpyxl
import pytest
from openpyxl.utils import range_boundaries
from openpyxl.worksheet.table import Table, TableStyleInfo

from backend.src.domain.cde.vitro_core import sheets
from backend.src.domain.cde.vitro_core.kit_status_export import (
    KIT_REV_DATE_COL,
    KIT_REVISION_COL,
    KIT_STATUS_COL,
    xlsx_add_kit_status,
)

KIT = "АТ-РД-КЖ1-1-00"
KIT2 = "АТ-РД-ОВ2-С-00"
KIT3 = "АТ-РД-КЖ1-2-00"  # отсутствует в БД


def _rows() -> list[dict]:
    raw = [
        (1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-01-10", "1.0"),
        (2, f"{KIT}-1.PDF", KIT, "A", "1", "2026-01-20", "4.0"),
        (3, f"{KIT}-2.PDF", KIT, "B", "2", "2025-06-15", "2.0"),
        (4, f"{KIT2}-1.PDF", KIT2, "C", "1", "2025-07-01", "11.0"),
    ]
    return [
        {
            "id": r[0],
            "leaf": r[1],
            "complex": r[2],
            "status": r[3],
            "sheet_number": r[4],
            "status_date": r[5],
            "revision": r[6],
        }
        for r in raw
    ]


@pytest.fixture(autouse=True)
def _docs_source():
    rows = _rows()
    sheets.configure_source(lambda: rows)
    yield
    sheets.configure_source(lambda: [])


def build_source(
    with_table: bool = False,
    header_row: int = 1,
    merged_title: bool = False,
    blank_mid_row: bool = False,
    note_below: bool = False,
    empty_data: bool = False,
    wide_banner: bool = False,
    title_rows: int = 0,
    extra_sheet_table: bool = False,
) -> io.BytesIO:
    """Синтетический исходник «Шифр РД» с опциональными ловушками."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Комплекты"
    if title_rows:
        for _t in range(1, title_rows + 1):
            ws.cell(row=_t, column=1, value=f"Титул бланка {_t}")
        header_row = title_rows + 1
    if wide_banner:
        ws.cell(row=1, column=1, value="БАННЕР ОТЧЁТА")
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=8)
        header_row = 2
    if merged_title:
        ws.cell(row=header_row, column=1, value="График статусов")
        ws.merge_cells(
            start_row=header_row,
            start_column=1,
            end_row=header_row,
            end_column=3,
        )
        header_row += 1
    ws.cell(row=header_row, column=1, value="Шифр РД")
    ws.cell(row=header_row, column=2, value="Наименование")
    ws.cell(row=header_row, column=3, value="% готовности")
    data = [] if empty_data else [KIT, KIT2, KIT3]
    r = header_row
    for i, code in enumerate(data, start=1):
        r = header_row + i
        if blank_mid_row and i == 2:
            continue
        ws.cell(row=r, column=1, value=code)
        ws.cell(row=r, column=2, value=f"Работы {i}")
        ws.cell(row=r, column=3, value=50 + i)
    last = r
    if blank_mid_row and data:
        last = header_row + len(data)
    if with_table and not empty_data:
        tbl = Table(displayName="Таблица1", ref=f"A{header_row}:C{last}")
        tbl.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium9", showRowStripes=True
        )
        ws.add_table(tbl)
    if note_below and not empty_data:
        ws.cell(
            row=last + 2,
            column=1,
            value="Перевыпускаем 18.11. Выяснить что делаем с колодцами",
        )
    if extra_sheet_table:
        ws2 = wb.create_sheet("Прочее")
        ws2.append(["Что-то", "Ещё"])
        ws2.append(["a", "b"])
        tbl2 = Table(displayName="ТаблицаДругогоЛиста", ref="A1:B2")
        ws2.add_table(tbl2)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def export(source: io.BytesIO) -> bytes:
    return xlsx_add_kit_status(
        source, "Комплекты", None, None, KIT_STATUS_COL, sync_ts=None
    )


def table_parts(raw: bytes) -> list[str]:
    zf = zipfile.ZipFile(io.BytesIO(raw))
    return [n for n in zf.namelist() if "/tables/" in n]


def merges_overlap(ranges) -> bool:
    for i, a in enumerate(ranges):
        ac1, ar1, ac2, ar2 = a.bounds
        for b in ranges[i + 1:]:
            bc1, br1, bc2, br2 = b.bounds
            if not (ac2 < bc1 or bc2 < ac1 or ar2 < br1 or br2 < ar1):
                return True
    return False


def no_overlap_with_strip(ws, strip_ref: str = "D1:F1") -> bool:
    _, s_row, _, _e = range_boundaries(strip_ref)
    for rng in ws.merged_cells.ranges:
        if str(rng) == strip_ref:
            continue
        if rng.min_row <= s_row <= rng.max_row:
            return False
    return True


def test_01_source_with_table() -> None:
    out = export(build_source(with_table=True))
    assert len(out) > 0
    parts = table_parts(out)
    assert parts == []
    wb_out = openpyxl.load_workbook(io.BytesIO(out))
    ws_out = wb_out["Комплекты"]
    assert len(ws_out.tables) == 0
    assert "D1:F1" in [str(r) for r in ws_out.merged_cells.ranges]
    assert ws_out["D1"].value == "База актуальна на —"
    assert all(
        str(ws_out.cell(row=1, column=i).fill.start_color.rgb)[-6:] == "E8F0F8"
        for i in range(1, 5)
    )
    assert ws_out["A2"].value == "Шифр РД"
    assert (ws_out["D2"].value, ws_out["E2"].value, ws_out["F2"].value) == (
        KIT_STATUS_COL,
        KIT_REVISION_COL,
        KIT_REV_DATE_COL,
    )
    assert ws_out.auto_filter.ref == "A2:F5"
    assert not merges_overlap(list(ws_out.merged_cells.ranges))
    assert no_overlap_with_strip(ws_out)
    assert ws_out["D3"].value == "B"
    assert ws_out["E3"].value == "4.0"
    assert ws_out["F3"].value == "20.01.2026"
    assert ws_out["E4"].value == "11.0"
    assert ws_out["D5"].value == "План (не загружен)"
    assert ws_out["E5"].value in ("", None)
    wb_out.save(io.BytesIO())


def test_02_merged_title_above_header() -> None:
    out_m = export(build_source(merged_title=True))
    wb_m = openpyxl.load_workbook(io.BytesIO(out_m))
    ws_m = wb_m["Комплекты"]
    mr = [str(r) for r in ws_m.merged_cells.ranges]
    assert "D2:F2" in mr and "A1:C1" in mr
    assert not merges_overlap(list(ws_m.merged_cells.ranges))
    assert ws_m["A1"].value == "График статусов"
    assert ws_m["D2"].value == "База актуальна на —"
    assert ws_m["A3"].value == "Шифр РД"
    assert ws_m.auto_filter.ref == "A3:F6"
    assert (ws_m["D4"].value, ws_m["E4"].value, ws_m["F4"].value) == (
        "B",
        "4.0",
        "20.01.2026",
    )


def test_03_table_and_merged_title_together() -> None:
    out_both = export(build_source(with_table=True, merged_title=True))
    assert table_parts(out_both) == []
    wb_b = openpyxl.load_workbook(io.BytesIO(out_both))
    ws_b = wb_b["Комплекты"]
    assert not merges_overlap(list(ws_b.merged_cells.ranges))
    assert (
        ws_b["A3"].value,
        ws_b["D3"].value,
        ws_b["E3"].value,
    ) == ("Шифр РД", KIT_STATUS_COL, KIT_REVISION_COL)


def test_04_blank_mid_row_keeps_fact_rows() -> None:
    out_gap = export(build_source(blank_mid_row=True))
    wb_g = openpyxl.load_workbook(io.BytesIO(out_gap))
    ws_g = wb_g["Комплекты"]
    assert ws_g["D3"].value == "B"
    assert ws_g["D4"].value in ("", None) and ws_g["E4"].value in ("", None)
    assert ws_g["D5"].value == "План (не загружен)"
    assert ws_g["A5"].value == KIT3


def test_05_note_below_preserved() -> None:
    out_note = export(build_source(note_below=True))
    wb_n = openpyxl.load_workbook(io.BytesIO(out_note))
    ws_n = wb_n["Комплекты"]
    assert (
        ws_n["A7"].value
        == "Перевыпускаем 18.11. Выяснить что делаем с колодцами"
    )
    assert ws_n["D1"].value == "База актуальна на —"


def test_06_empty_table_no_autofilter() -> None:
    out_empty = export(build_source(empty_data=True))
    wb_e = openpyxl.load_workbook(io.BytesIO(out_empty))
    ws_e = wb_e["Комплекты"]
    assert ws_e["D1"].value == "База актуальна на —"
    assert ws_e["A2"].value == "Шифр РД"
    assert ws_e.auto_filter.ref in (None, "")
    zf_e = zipfile.ZipFile(io.BytesIO(out_empty))
    sheet_xml_e = zf_e.read("xl/worksheets/sheet1.xml").decode()
    assert "<autoFilter" not in sheet_xml_e


def test_07_wide_banner_above_header() -> None:
    out_banner = export(build_source(wide_banner=True))
    wb_w = openpyxl.load_workbook(io.BytesIO(out_banner))
    ws_w = wb_w["Комплекты"]
    mr_w = [str(r) for r in ws_w.merged_cells.ranges]
    assert not merges_overlap(list(ws_w.merged_cells.ranges))
    assert "A1:H1" in mr_w and "I2:K2" in mr_w
    assert ws_w["I2"].value == "База актуальна на —"
    assert ws_w["A3"].value == "Шифр РД"
    assert (
        ws_w["I3"].value,
        ws_w["J3"].value,
        ws_w["K3"].value,
    ) == (KIT_STATUS_COL, KIT_REVISION_COL, KIT_REV_DATE_COL)
    assert (ws_w["I4"].value, ws_w["J4"].value, ws_w["K4"].value) == (
        "B",
        "4.0",
        "20.01.2026",
    )
    assert not merges_overlap(list(ws_w.merged_cells.ranges))


def test_08_other_sheet_table_preserved() -> None:
    out_two = export(build_source(extra_sheet_table=True))
    wb_t = openpyxl.load_workbook(io.BytesIO(out_two))
    assert len(wb_t["Прочее"].tables) == 1
    assert len(wb_t["Комплекты"].tables) == 0


def test_09_plain_source_regression() -> None:
    out_plain = export(build_source())
    wb_p = openpyxl.load_workbook(io.BytesIO(out_plain))
    ws_p = wb_p["Комплекты"]
    assert table_parts(out_plain) == []
    assert ws_p["A2"].value == "Шифр РД"
    assert ws_p.auto_filter.ref == "A2:F5"
    assert ws_p["D4"].value == "C"


def test_10_title_rows_above_header_not_shifted() -> None:
    out_title = export(build_source(title_rows=2))
    wb_tt = openpyxl.load_workbook(io.BytesIO(out_title))
    ws_t = wb_tt["Комплекты"]
    mr_t = [str(r) for r in ws_t.merged_cells.ranges]
    assert (ws_t["A1"].value, ws_t["A2"].value) == (
        "Титул бланка 1",
        "Титул бланка 2",
    )
    assert "D3:F3" in mr_t
    assert ws_t["D3"].value == "База актуальна на —"
    assert all(
        str(ws_t.cell(row=3, column=i).fill.start_color.rgb)[-6:] == "E8F0F8"
        for i in range(1, 5)
    )
    assert all(
        str(ws_t.cell(row=r, column=1).fill.start_color.rgb)[-6:] != "E8F0F8"
        for r in (1, 2)
    )
    assert ws_t["A4"].value == "Шифр РД"
    assert (ws_t["D4"].value, ws_t["E4"].value, ws_t["F4"].value) == (
        KIT_STATUS_COL,
        KIT_REVISION_COL,
        KIT_REV_DATE_COL,
    )
    assert ws_t["D5"].value == "B"
    assert ws_t.auto_filter.ref == "A4:F7"
    assert no_overlap_with_strip(ws_t, "D3:F3")
