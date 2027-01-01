"""CDE-tracker: «Обновить статусы комплектов» во внешнем Excel (патчи 21/22).

Порт функции `_xlsx_add_kit_status` и её помощников из vitro/ui/export.py
без Streamlit/SQLite. Данные статусов и ревизий приходят словарями
(например, из `sheets.get_kit_statuses()` / `get_kit_revision_info()`),
либо сервис передаёт их явно (maps) — глобальное состояние не требуется.

Три колонки справа: «Статус комплекта», «Ревизия комплекта», «Дата ревизии»;
полоса «База актуальна на …» строкой над шапкой; сохранение структуры
книги: снятие ListObject целевого листа, пересборка merge-диапазонов,
автофильтр по шапке и данным (без данных не ставится), поиск колонки
шифра по нормализованным названиям.
"""

from __future__ import annotations

import io
from datetime import datetime

import openpyxl
import pandas as pd
from backend.src.domain.cde.vitro_core.plan_core import (
    KIT_STATUS_PASSED,
    _is_gis_kit,
    _vitro_claim_index,
)
from backend.src.domain.cde.vitro_core.sheets import (
    KIT_STATUS_LOADED,
    KIT_STATUS_NOT_LOADED,
    get_kit_revision_info,
    get_kit_statuses,
    normalize_kit_code,
)
from backend.src.domain.cde.vitro_core.time_utils import fmt_msk
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, range_boundaries

KIT_STATUS_COL = "Статус комплекта"
KIT_REVISION_COL = "Ревизия комплекта"
KIT_REV_DATE_COL = "Дата ревизии"

_KIT_HEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
_KIT_BORDER_SIDE = Side(style="thin", color="808080")
_KIT_TABLE_BORDER = Border(
    left=_KIT_BORDER_SIDE,
    right=_KIT_BORDER_SIDE,
    top=_KIT_BORDER_SIDE,
    bottom=_KIT_BORDER_SIDE,
)
_KIT_DATE_FILL = PatternFill("solid", fgColor="E8F0F8")

_KIT_CODE_HEADERS = ("ШИФР РД", "ШИФР КОМПЛЕКТА", "КОМПЛЕКТ")


def _kit_sync_caption(sync_ts) -> str:
    """Текст полосы актуальности базы: «База актуальна на … (МСК)»."""
    return f"База актуальна на {fmt_msk(sync_ts, with_msk_label=True)}"


def _norm_header(h) -> str:
    """Заголовок колонки Excel → каноническая форма для сравнения."""
    s = " ".join(str(h).replace("\xa0", " ").split())
    return normalize_kit_code(s)


def _find_kit_code_column(df: pd.DataFrame):
    """Колонка с шифрами комплектов во внешнем перечне."""
    norm = {_norm_header(h): h for h in df.columns}
    for want in _KIT_CODE_HEADERS:
        if want in norm:
            return norm[want]
    for h_norm, h in norm.items():
        if "ШИФР" in h_norm:
            return h
    return None


def _empty_kit_metrics() -> dict:
    """Пустые kit-значения для строки без сопоставления (22.18)."""
    return {"status": KIT_STATUS_NOT_LOADED, "revision": "", "date": ""}


def _rev_sort_key(value) -> float:
    """Числовое сравнение ревизий («2.0» < «10.0»), нечисловое → -1."""
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return -1.0


def _date_sort_key(value) -> tuple:
    """Ключ сравнения дат «ДД.ММ.ГГГГ»; неразбираемая → (0,0,0)."""
    try:
        d = datetime.strptime(str(value).strip(), "%d.%m.%Y")
    except (TypeError, ValueError):
        return (0, 0, 0)
    return (d.year, d.month, d.day)


def _merge_kit_metrics(items) -> dict:
    """Максимум ревизии и крайняя дата по нескольким комплексам базы."""
    best_rev, best_rev_key = "", -1.0
    best_date, best_date_key = "", (0, 0, 0)
    for m in items or []:
        rev = str((m or {}).get("revision") or "")
        rk = _rev_sort_key(rev)
        if rk > best_rev_key:
            best_rev_key, best_rev = rk, rev
        dt = str((m or {}).get("date") or "")
        dk = _date_sort_key(dt)
        if dk > best_date_key:
            best_date_key, best_date = dk, dt
    return {"revision": best_rev, "date": best_date}


def _resolve_kit_codes(keys, statuses: dict | None = None,
                       metrics: dict | None = None) -> dict:
    """{нормализованный шифр Excel: kit-значения} (патч 22.18).

    Единый индекс зачёта «Плана выдачи» (_vitro_claim_index →
    _kit_matches_complex). statuses/metrics — словари
    get_kit_statuses()/get_kit_revision_info(include_invalid=True);
    если не переданы — берутся из настроенного источника sheets.
    """
    if metrics is None:
        metrics = get_kit_revision_info(include_invalid=True)
    if statuses is None:
        statuses = get_kit_statuses()

    claims = _vitro_claim_index(list(metrics), list(keys or ()))
    matched_by_key: dict = {}
    for db_code, excel_code in claims.items():
        matched_by_key.setdefault(excel_code, []).append(db_code)

    resolved: dict = {}
    for key in keys or ():
        if not key:
            continue
        matched = matched_by_key.get(key, [])
        if not matched:
            if _is_gis_kit(key):
                resolved[key] = {
                    "status": KIT_STATUS_PASSED,
                    "revision": "",
                    "date": "",
                }
            else:
                resolved[key] = _empty_kit_metrics()
            continue

        merged = _merge_kit_metrics([metrics[cx] for cx in matched])
        if _is_gis_kit(key):
            status = KIT_STATUS_LOADED
        else:
            known = [statuses[cx] for cx in matched if cx in statuses]
            graded = [s for s in known if s in ("A", "B", "C")]
            if graded:
                status = max(graded, key="ABC".index)
            elif known and all(s == KIT_STATUS_LOADED for s in known):
                status = KIT_STATUS_LOADED
            elif known:
                status = KIT_STATUS_NOT_LOADED
            else:
                status = KIT_STATUS_LOADED
        resolved[key] = {
            "status": status,
            "revision": merged["revision"],
            "date": merged["date"],
        }
    return resolved


def _apply_kit_statuses_resolved(df: pd.DataFrame, col: str,
                                 statuses: dict | None = None,
                                 metrics: dict | None = None) -> tuple:
    """Kit-колонки по базе + список несопоставленных шифров."""
    codes = df[col].tolist()
    keys: list = []
    seen: set = set()
    for code in codes:
        key = normalize_kit_code(code)
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    resolved = _resolve_kit_codes(tuple(keys), statuses, metrics)

    out = df.copy()
    status_list: list = []
    revisions: list = []
    dates: list = []
    unmatched: list = []
    for code in codes:
        key = normalize_kit_code(code)
        info = resolved.get(key) if key else None
        if info is None:
            info = _empty_kit_metrics()
        status_list.append(info["status"])
        revisions.append(info["revision"])
        dates.append(info["date"])
        if key and info["status"] == KIT_STATUS_NOT_LOADED:
            try:
                raw = "" if pd.isna(code) else str(code).strip()
            except (TypeError, ValueError):
                raw = str(code).strip()
            if raw and raw not in unmatched:
                unmatched.append(raw)

    out[KIT_STATUS_COL] = status_list
    out[KIT_REVISION_COL] = revisions
    out[KIT_REV_DATE_COL] = dates
    return out, unmatched


def _apply_kit_statuses(df: pd.DataFrame, col: str, statuses: dict,
                        rev_info: dict | None = None) -> pd.DataFrame:
    """Добавляет kit-колонки в конец таблицы (патчи 21/22)."""
    out = df.copy()
    out[KIT_STATUS_COL] = [
        statuses.get(normalize_kit_code(code), KIT_STATUS_NOT_LOADED)
        for code in out[col].tolist()
    ]
    if rev_info is not None:
        rev_rows = [
            rev_info.get(normalize_kit_code(code), {})
            for code in out[col].tolist()
        ]
        out[KIT_REVISION_COL] = [r.get("revision", "") for r in rev_rows]
        out[KIT_REV_DATE_COL] = [r.get("date", "") for r in rev_rows]
    return out


# ---------------------------------------------------------------------------
#  Поиск листа и колонки шифров во внешнем Excel
# ---------------------------------------------------------------------------
def _read_excel(data: bytes, **kwargs) -> pd.DataFrame:
    return pd.read_excel(io.BytesIO(data), **kwargs)


def _find_header_row_in_excel_for_sheet(data: bytes, sheet_name: str) -> int:
    raw = _read_excel(data, sheet_name=sheet_name, header=None, nrows=50)
    for row_idx in range(len(raw)):
        for val in raw.iloc[row_idx].tolist():
            if val is None or (isinstance(val, float) and pd.isna(val)):
                continue
            s = str(val).replace("\xa0", " ").lower()
            if "шифр" in s or "комплект" in s:
                return row_idx
    return 0


def _find_kit_code_sheet(data: bytes) -> tuple:
    """(имя_листа, DataFrame, имя_колонки) или (None, None, None)."""
    try:
        xl = pd.ExcelFile(io.BytesIO(data))
        sheet_names = xl.sheet_names
    except Exception:  # noqa: BLE001 — невалидный файл
        return None, None, None
    for sheet_name in sheet_names:
        header_row = _find_header_row_in_excel_for_sheet(data, sheet_name)
        try:
            df = _read_excel(data, sheet_name=sheet_name, header=header_row)
        except Exception:  # noqa: BLE001
            continue
        if df.empty:
            continue
        col = _find_kit_code_column(df)
        if col is not None:
            return sheet_name, df, col
    return None, None, None


# ---------------------------------------------------------------------------
#  Стилизованная выгрузка «с нуля» (режим 2: DataFrame)
# ---------------------------------------------------------------------------
def _styled_df_to_xlsx(df: pd.DataFrame, sheet_name: str = "Комплекты",
                       sync_ts=None) -> bytes:
    """Режим 2 _xlsx_add_kit_status: сборка книги «с нуля» (патч 22)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (sheet_name or "Комплекты")[:31]

    n_cols = len(df.columns)
    last_letter = get_column_letter(max(n_cols, 1))
    kit_idx = {
        i
        for i, name in enumerate(df.columns, start=1)
        if name in (KIT_STATUS_COL, KIT_REVISION_COL, KIT_REV_DATE_COL)
    }

    for i in range(1, n_cols + 1):
        _c = ws.cell(row=1, column=i)
        _c.border = Border(
            left=_KIT_BORDER_SIDE if i == 1 else None,
            right=_KIT_BORDER_SIDE if i == n_cols else None,
            top=_KIT_BORDER_SIDE,
            bottom=_KIT_BORDER_SIDE,
        )
        _c.fill = _KIT_DATE_FILL
    _ks = min(kit_idx) if kit_idx else 1
    _ke = max(kit_idx) if kit_idx else n_cols
    strip = ws.cell(row=1, column=_ks, value=_kit_sync_caption(sync_ts))
    strip.font = Font(bold=True)
    strip.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells(start_row=1, start_column=_ks, end_row=1, end_column=_ke)
    ws.row_dimensions[1].height = 22

    for i, name in enumerate(df.columns, start=1):
        c = ws.cell(row=2, column=i, value=str(name))
        c.font = Font(bold=True)
        c.border = _KIT_TABLE_BORDER
        if i in kit_idx:
            c.fill = _KIT_HEADER_FILL
            c.alignment = Alignment(wrap_text=True, vertical="center")

    for r_offset, (_, row) in enumerate(df.iterrows()):
        r = 3 + r_offset
        for i, name in enumerate(df.columns, start=1):
            val = row[name]
            if pd.isna(val):
                val = ""
            elif not isinstance(val, (str, int, float, bool)):
                val = str(val)
            c = ws.cell(row=r, column=i, value=val)
            c.border = _KIT_TABLE_BORDER
            if i in kit_idx:
                c.alignment = Alignment(horizontal="center", vertical="center")

    ws.auto_filter.ref = f"A2:{last_letter}{2 + len(df)}"

    for i, name in enumerate(df.columns, start=1):
        lens = [len(str(name))]
        lens += [
            len(str(v))
            for v in df[name].tolist()[:200]
            if v is not None and not pd.isna(v)
        ]
        ws.column_dimensions[get_column_letter(i)].width = min(
            max(lens, default=8) + 2, 60
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
#  Пофайловая правка исходного внешнего Excel (режим 1)
# ---------------------------------------------------------------------------
def _styled_upload_to_xlsx(
    uploaded_file,
    sheet_name: str,
    kit_col: str | None,
    statuses: dict | None,
    status_col_name: str,
    sync_ts=None,
    metrics: dict | None = None,
) -> bytes:
    """Правка ИСХОДНОГО файла (21.x+22): три kit-колонки и полоса даты."""
    wb = openpyxl.load_workbook(uploaded_file, read_only=False, keep_vba=False)
    ws = wb[sheet_name]

    # 0. Таблицы Excel (ListObject) целевого листа снимаются (фикс 22.2)
    if ws.tables:
        for _tbl_name in list(ws.tables):
            del ws.tables[_tbl_name]

    # 1. Строка заголовка и колонка шифров
    header_row_idx = None
    kit_col_num = None
    for cell_row in ws.iter_rows(
        min_row=1, max_row=50, max_col=ws.max_column
    ):
        for cell in cell_row:
            if cell.value is not None and str(
                cell.value
            ).replace("\xa0", " ").strip():
                norm = _norm_header(str(cell.value))
                for want in _KIT_CODE_HEADERS:
                    if norm == want:
                        header_row_idx = cell.row
                        kit_col_num = cell.column
                        break
                if header_row_idx:
                    break
            if header_row_idx:
                break
        if header_row_idx:
            break

    if header_row_idx is None:
        # fallback: pandas + сборка «с нуля»
        uploaded_file.seek(0) if hasattr(uploaded_file, "seek") else None
        df_fb = pd.read_excel(uploaded_file, sheet_name=sheet_name)
        fb_col = kit_col or _find_kit_code_column(df_fb)
        if fb_col is None:
            return _styled_df_to_xlsx(
                df_fb, sheet_name=(sheet_name or "Комплекты")[:31],
                sync_ts=sync_ts,
            )
        df_fb, _ = _apply_kit_statuses_resolved(
            df_fb, fb_col, statuses, metrics
        )
        return _styled_df_to_xlsx(
            df_fb, sheet_name=(sheet_name or "Комплекты")[:31],
            sync_ts=sync_ts,
        )

    # 2. Merge-диапазоны исходника снимаются до вставки строки (фикс 22.3)
    src_merges = [str(_r) for _r in ws.merged_cells.ranges]
    for _m in src_merges:
        ws.unmerge_cells(_m)

    # 3. Последняя колонка и последняя строка данных
    max_col = ws.max_column
    last_row = header_row_idx
    for r in range(header_row_idx + 1, ws.max_row + 1):
        val = ws.cell(row=r, column=kit_col_num).value
        if val is not None and not pd.isna(val):
            last_row = r

    # 4. Три новые kit-колонки справа
    col_status = max_col + 1
    col_rev = max_col + 2
    col_date = max_col + 3
    last_letter = get_column_letter(col_date)

    # 5. Полоса даты СРАЗУ НАД строкой шапки
    strip_row = header_row_idx
    ws.insert_rows(strip_row)
    header_row_idx += 1
    last_row += 1

    for i in range(1, col_date + 1):
        _c = ws.cell(row=strip_row, column=i)
        _c.border = Border(
            left=_KIT_BORDER_SIDE if i == 1 else None,
            right=_KIT_BORDER_SIDE if i == col_date else None,
            top=_KIT_BORDER_SIDE,
            bottom=_KIT_BORDER_SIDE,
        )
        _c.fill = _KIT_DATE_FILL
    strip = ws.cell(
        row=strip_row, column=col_status, value=_kit_sync_caption(sync_ts)
    )
    strip.font = Font(bold=True)
    strip.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells(
        start_row=strip_row,
        start_column=col_status,
        end_row=strip_row,
        end_column=col_date,
    )
    ws.row_dimensions[strip_row].height = 22

    # 5.1. Возврат merges исходника: ниже полосы — сдвиг, выше — нет,
    # накрывающий место вставки — расширяется на строку
    for _m in src_merges:
        _c1, _r1, _c2, _r2 = range_boundaries(_m)
        if _r1 >= strip_row:
            _r1 += 1
            _r2 += 1
        elif _r2 >= strip_row:
            _r2 += 1
        ws.merge_cells(
            start_row=_r1, start_column=_c1, end_row=_r2, end_column=_c2
        )

    # 6. Шапки трёх kit-колонок
    for col_num, name in (
        (col_status, status_col_name),
        (col_rev, KIT_REVISION_COL),
        (col_date, KIT_REV_DATE_COL),
    ):
        c = ws.cell(row=header_row_idx, column=col_num, value=name)
        c.font = Font(bold=True)
        c.fill = _KIT_HEADER_FILL
        c.border = _KIT_TABLE_BORDER
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(col_num)].width = 16

    # 7. Батч-вычисление kit-значений (словарь {фактическая строка: шифр})
    row_codes = {}
    for r in range(header_row_idx + 1, last_row + 1):
        val = ws.cell(row=r, column=kit_col_num).value
        if val is not None and not pd.isna(val):
            row_codes[r] = val

    norm_keys: list = []
    seen_keys: set = set()
    for code in row_codes.values():
        key = normalize_kit_code(code)
        if key and key not in seen_keys:
            seen_keys.add(key)
            norm_keys.append(key)
    resolved = _resolve_kit_codes(tuple(norm_keys), statuses, metrics)

    # 8. Значения трёх kit-колонок в фактические строки
    for r, code in row_codes.items():
        norm = normalize_kit_code(code)
        info = resolved.get(norm) or _empty_kit_metrics()
        for col_num, value in (
            (col_status, info["status"]),
            (col_rev, info["revision"]),
            (col_date, info["date"]),
        ):
            c = ws.cell(row=r, column=col_num, value=value)
            c.alignment = Alignment(horizontal="center", vertical="center")

    # 9. Тонкие границы у всех ячеек таблицы
    for r in range(header_row_idx, last_row + 1):
        for i in range(1, col_date + 1):
            ws.cell(row=r, column=i).border = _KIT_TABLE_BORDER

    # 10. Автофильтр по шапке+данным (полоса не входит); без данных — нет
    if last_row > header_row_idx:
        ws.auto_filter.ref = f"A{header_row_idx}:{last_letter}{last_row}"
    else:
        ws.auto_filter.ref = None

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_add_kit_status(
    source,
    sheet_name: str = "Комплекты",
    kit_col: str | None = None,
    statuses: dict | None = None,
    status_col_name: str = KIT_STATUS_COL,
    sync_ts=None,
    metrics: dict | None = None,
) -> bytes:
    """Стилизованная выгрузка перечня комплектов (патчи 21/22).

    source — pd.DataFrame с уже добавленными kit-колонками (режим 2)
    или байты/файл внешнего Excel (режим 1, пофайловая правка).
    statuses/metrics — карты статусов и ревизий комплексов проекта;
    если не переданы, берутся из настроенного источника sheets.
    """
    if isinstance(source, pd.DataFrame):
        return _styled_df_to_xlsx(
            source, sheet_name=sheet_name, sync_ts=sync_ts
        )
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    return _styled_upload_to_xlsx(
        source,
        sheet_name,
        kit_col,
        statuses,
        status_col_name,
        sync_ts,
        metrics,
    )


def extract_filename(filename: str) -> str:
    """Имя файла без расширения (патч 21.3)."""
    name = filename or "file"
    if "." in name:
        name = name.rsplit(".", 1)[0]
    return name
