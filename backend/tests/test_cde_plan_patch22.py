"""Портированные регресс-тесты test_patch22 (73 проверки, openpyxl).

Оригинал: vitro-tracker/scripts/test_patch22.py. Здесь — на pytest, без
SQLite: срез documents задаётся через sheets.configure_source.
Проверяются «Ревизия комплекта», «Дата ревизии» и стилизованная выгрузка
_xlsx_add_kit_status (режим DataFrame).
"""

from __future__ import annotations

import io

import openpyxl
import pandas as pd
import pytest

from backend.src.domain.cde.vitro_core import sheets
from backend.src.domain.cde.vitro_core.kit_status_export import (
    KIT_REV_DATE_COL,
    KIT_REVISION_COL,
    KIT_STATUS_COL,
    _apply_kit_statuses,
    _find_kit_code_column,
)
from backend.src.domain.cde.vitro_core.kit_status_export import (
    xlsx_add_kit_status as _xlsx_add_kit_status,
)
from backend.src.domain.cde.vitro_core.sheets import (
    KIT_STATUS_NOT_LOADED,
    _format_rev_date,
    _kit_revision_from_rows,
    _rev_key,
    get_kit_revision_info,
    get_kit_status,
    get_kit_statuses,
)

KIT = "АТ-РД-КЖ1-1-00"
KIT2 = "АТ-РД-ОВ2-С-00"        # латинские двойники
KIT_ABSENT = "АТ-РД-ХХ9-9-99"  # заведомо отсутствует в БД


@pytest.fixture(autouse=True)
def _docs_source():
    holder: dict[str, list] = {"rows": []}
    sheets.configure_source(lambda: holder["rows"])
    yield holder
    sheets.configure_source(lambda: [])


def seed_documents(holder, rows) -> None:
    """rows: (id, leaf, complex, status, sheet_number, status_date, revision)."""
    holder["rows"] = [
        {
            "id": r[0],
            "leaf": r[1],
            "complex": r[2],
            "status": r[3],
            "sheet_number": r[4],
            "status_date": r[5],
            "revision": r[6],
        }
        for r in rows
    ]


def test_rev_key_and_format_date() -> None:
    # БЛОК 1.1 — _rev_key: числовое сравнение ревизий
    assert _rev_key("2.0") < _rev_key("10.0")
    assert _rev_key("10.0") == 10.0
    assert _rev_key(" 3.0 ") == 3.0
    assert _rev_key("") == -1.0
    assert _rev_key(None) == -1.0
    assert _rev_key("И") == -1.0
    # БЛОК 1.2 — _format_rev_date: ISO → ДД.ММ.ГГГГ
    assert _format_rev_date("2026-11-19T11:46:00") == "19.11.2026"
    assert _format_rev_date("2025-06-01") == "01.06.2025"
    assert _format_rev_date("") == ""
    assert _format_rev_date(None) == ""
    assert _format_rev_date("не дата") == ""


def test_kit_revision_from_rows_core() -> None:
    # БЛОК 1.3 — _kit_revision_from_rows: чистое ядро
    rev, dt = _kit_revision_from_rows(
        [
            {"revision": "2.0", "status_date": "2025-03-01T10:00:00"},
            {"revision": "10.0", "status_date": "2026-01-15T09:00:00"},
            {"revision": "1.0", "status_date": "2024-12-31"},
        ]
    )
    assert rev == "10.0"
    assert dt == "15.01.2026"

    rev, dt = _kit_revision_from_rows(
        [
            {"revision": "", "status_date": None},
            {"revision": "И", "status_date": "мусор"},
        ]
    )
    assert rev == ""
    assert dt == ""

    rev, dt = _kit_revision_from_rows([])
    assert (rev, dt) == ("", "")

    rev, dt = _kit_revision_from_rows(
        [{"revision": "5.0", "status_date": "2025-05-05"}]
    )
    assert (rev, dt) == ("5.0", "05.05.2025")


def test_get_kit_revision_info_from_source(_docs_source) -> None:
    # БЛОК 1.4 — get_kit_revision_info: расчёт по срезу
    seed_documents(
        _docs_source,
        [
            (1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-01-10", "1.0"),
            (2, f"{KIT}-1.PDF", KIT, "A", "1", "2026-01-20", "10.0"),
            (3, f"{KIT}-2.PDF", KIT, "B", "2", "2025-06-15", "2.0"),
            (4, f"{KIT}-3.PDF", KIT, "И", "3", "2026-03-03", ""),
        ],
    )
    info = get_kit_revision_info(KIT)[KIT]
    assert info["revision"] == "10.0"
    assert info["date"] == "03.03.2026"
    assert set(info.keys()) == {"revision", "date"}

    seed_documents(
        _docs_source,
        [
            (1, f"{KIT}-1.PDF", KIT, "B", "1", "2025-01-10", "99.0"),
            (2, f"{KIT}-1.PDF", KIT, "B", "1", "2026-01-10", "2.0"),
        ],
    )
    info = get_kit_revision_info(KIT)[KIT]
    assert info["revision"] == "2.0"
    assert info["date"] == "10.01.2026"

    seed_documents(
        _docs_source,
        [(1, f"{KIT}-1.PDF", KIT, "АННУЛИРОВАНО", "1", "2026-05-01", "7.0")],
    )
    info = get_kit_revision_info(KIT)[KIT]
    assert info["revision"] == "7.0"
    assert info["date"] == "01.05.2026"

    seed_documents(
        _docs_source,
        [(1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-06-01", "")],
    )
    info = get_kit_revision_info(KIT)[KIT]
    assert info["revision"] == ""
    assert info["date"] == "01.06.2025"

    seed_documents(
        _docs_source,
        [(1, f"{KIT2}-1.PDF", KIT2, "A", "1", "2025-06-01", "3.0")],
    )
    latin_mix = "AT-PД-OB2-C-00"
    info = get_kit_revision_info(latin_mix)[KIT2]
    assert info["revision"] == "3.0"

    info = get_kit_revision_info(KIT_ABSENT)[KIT_ABSENT]
    assert info == {"revision": "", "date": ""}

    info = get_kit_revision_info(["", None, KIT2])
    assert info == {KIT2: {"revision": "3.0", "date": "01.06.2025"}}

    seed_documents(
        _docs_source,
        [
            (1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-06-01", "4.0"),
            (2, f"{KIT2}-1.PDF", KIT2, "B", "1", "2025-07-01", "5.0"),
        ],
    )
    all_info = get_kit_revision_info()
    assert set(all_info.keys()) == {KIT, KIT2}
    assert get_kit_revision_info([KIT, KIT2]) == all_info

    # БЛОК 1.5 — регрессия патча 21: get_kit_statuses не сломан
    sts = get_kit_statuses()
    assert sts[KIT] == "A"
    assert sts[KIT2] == "B"
    assert get_kit_status(KIT) == sts[KIT]
    assert get_kit_statuses(KIT_ABSENT) == {KIT_ABSENT: KIT_STATUS_NOT_LOADED}


def test_apply_kit_statuses_columns(_docs_source) -> None:
    # БЛОК 2 — _apply_kit_statuses(..., rev_info): три kit-колонки
    seed_documents(
        _docs_source,
        [
            (1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-06-01", "4.0"),
            (2, f"{KIT2}-1.PDF", KIT2, "B", "1", "2025-07-01", "5.0"),
        ],
    )
    df_src = pd.DataFrame(
        {
            "Шифр РД": [KIT, KIT_ABSENT, "", None],
            "Название": ["Комплект КЖ1", "Нет в Витро", "", ""],
        }
    )
    statuses = get_kit_statuses([KIT, KIT_ABSENT])
    rev_info = get_kit_revision_info([KIT, KIT_ABSENT])
    out = _apply_kit_statuses(df_src, "Шифр РД", statuses, rev_info)

    assert list(out.columns)[:2] == ["Шифр РД", "Название"]
    assert list(out.columns)[2:] == [
        KIT_STATUS_COL,
        KIT_REVISION_COL,
        KIT_REV_DATE_COL,
    ]
    assert out[KIT_STATUS_COL].iloc[0] == "A"
    assert out[KIT_REVISION_COL].iloc[0] == "4.0"
    assert out[KIT_REV_DATE_COL].iloc[0] == "01.06.2025"
    assert out[KIT_STATUS_COL].iloc[1] == KIT_STATUS_NOT_LOADED
    assert out[KIT_REVISION_COL].iloc[1] == ""
    assert out[KIT_REV_DATE_COL].iloc[1] == ""
    assert out[KIT_STATUS_COL].iloc[2] == KIT_STATUS_NOT_LOADED
    assert out[KIT_REVISION_COL].iloc[2] == ""
    assert out[KIT_REV_DATE_COL].iloc[3] == ""
    assert list(df_src.columns) == ["Шифр РД", "Название"]

    out21 = _apply_kit_statuses(df_src, "Шифр РД", statuses)
    assert list(out21.columns)[2:] == [KIT_STATUS_COL]


def test_xlsx_add_kit_status_styles(_docs_source) -> None:
    # БЛОК 3 — _xlsx_add_kit_status: стилизованная выгрузка (DataFrame)
    seed_documents(
        _docs_source,
        [
            (1, f"{KIT}-1.PDF", KIT, "A", "1", "2025-06-01", "4.0"),
            (2, f"{KIT2}-1.PDF", KIT2, "B", "1", "2025-07-01", "5.0"),
        ],
    )
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws_src = wb.active
    ws_src.append(["Наименование", "Шифр РД"])
    ws_src.append(["Комплект КЖ1", KIT])
    ws_src.append(["Комплект ОВ2", KIT2])
    ws_src.append(["Нет в Витро", KIT_ABSENT])
    wb.save(buf)
    df_up = pd.read_excel(io.BytesIO(buf.getvalue()))

    col = _find_kit_code_column(df_up)
    assert col == "Шифр РД"
    statuses = get_kit_statuses([KIT, KIT2, KIT_ABSENT])
    rev_info = get_kit_revision_info([KIT, KIT2, KIT_ABSENT])
    result = _apply_kit_statuses(df_up, col, statuses, rev_info)

    xlsx_bytes = _xlsx_add_kit_status(
        result, sync_ts="2026-11-19T11:46:00", sheet_name="Комплекты"
    )
    assert isinstance(xlsx_bytes, bytes) and len(xlsx_bytes) > 0

    wb2 = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb2.active
    n_cols = len(result.columns)
    n_rows = len(result)
    last_letter = openpyxl.utils.get_column_letter(n_cols)
    kit_idx = sorted(
        result.columns.get_loc(c) + 1
        for c in (KIT_STATUS_COL, KIT_REVISION_COL, KIT_REV_DATE_COL)
    )
    other_idx = [i for i in range(1, n_cols + 1) if i not in kit_idx]

    def has_thin_border(c) -> bool:
        b = c.border
        return all(
            getattr(b, s).style == "thin"
            for s in ("left", "right", "top", "bottom")
        )

    kit_first = openpyxl.utils.get_column_letter(min(kit_idx))
    kit_last = openpyxl.utils.get_column_letter(max(kit_idx))
    strip_ref = f"{kit_first}1:{kit_last}1"
    merged = [str(r) for r in ws.merged_cells.ranges]
    assert strip_ref in merged
    assert ws.cell(row=1, column=min(kit_idx)).value == (
        "База актуальна на 19.11.2026, 11:46 (МСК)"
    )
    assert ws.cell(row=1, column=min(kit_idx)).font.bold is True
    assert (
        ws.cell(row=1, column=min(kit_idx)).alignment.horizontal == "center"
    )
    assert all(
        str(ws.cell(row=1, column=i).fill.start_color.rgb)[-6:] == "E8F0F8"
        for i in range(1, n_cols + 1)
        if i not in set(kit_idx[1:])
    )
    assert (
        all(
            ws.cell(row=1, column=i).border.top.style == "thin"
            and ws.cell(row=1, column=i).border.bottom.style == "thin"
            for i in range(1, n_cols + 1)
        )
        and ws.cell(row=1, column=1).border.left.style == "thin"
        and ws.cell(row=1, column=n_cols).border.right.style == "thin"
    )
    assert ws.cell(row=2, column=1).value == result.columns[0]
    assert all(ws.cell(row=2, column=i).font.bold for i in range(1, n_cols + 1))
    assert all(
        has_thin_border(ws.cell(row=2, column=i)) for i in range(1, n_cols + 1)
    )
    assert all(
        str(ws.cell(row=2, column=i).fill.start_color.rgb)[-6:] == "D9E1F2"
        for i in kit_idx
    )
    assert all(
        str(ws.cell(row=2, column=i).fill.start_color.rgb)[-6:] != "D9E1F2"
        for i in other_idx
    )
    assert all(
        has_thin_border(ws.cell(row=r, column=i))
        for r in range(3, 3 + n_rows)
        for i in range(1, n_cols + 1)
    )
    assert all(
        ws.cell(row=r, column=i).alignment.horizontal == "center"
        for r in range(3, 3 + n_rows)
        for i in kit_idx
    )
    assert all(
        ws.cell(row=3, column=i).alignment.horizontal != "center"
        for i in other_idx
    )
    assert ws.auto_filter.ref == f"A2:{last_letter}{n_rows + 2}"

    c_stat = result.columns.get_loc(KIT_STATUS_COL) + 1
    c_rev = result.columns.get_loc(KIT_REVISION_COL) + 1
    c_date = result.columns.get_loc(KIT_REV_DATE_COL) + 1
    assert ws.cell(row=3, column=c_stat).value == "A"
    assert ws.cell(row=3, column=c_rev).value == "4.0"
    assert ws.cell(row=3, column=c_date).value == "01.06.2025"
    assert ws.cell(row=4, column=c_date).value == "01.07.2025"
    assert ws.cell(row=5, column=c_stat).value == KIT_STATUS_NOT_LOADED
    assert ws.cell(row=5, column=c_rev).value in ("", None)
    assert all(
        (ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width or 0)
        > 0
        for i in range(1, n_cols + 1)
    )

    xlsx_empty = _xlsx_add_kit_status(result, sync_ts=None)
    wb3 = openpyxl.load_workbook(io.BytesIO(xlsx_empty))
    assert (
        wb3.active.cell(row=1, column=min(kit_idx)).value
        == "База актуальна на —"
    )
