"""CDE-tracker: «План выдачи комплектов» — порт vitro/ui/plan.py.

Все расчёты — чистые функции: данные (DataFrame/списки строк) приходят
снаружи из сервиса/репозитория, БД и Streamlit здесь нет.

Состав:
  * сопоставление шифров plan_kits ↔ documents (патч 22.15: точное
    совпадение, «шифр + пробел + не-шифровый хвост», ГИС-дроби, близнецы);
  * `build_overview` — общая таблица комплектов (план + Витро);
  * `plan_totals` — числа бубликов «Комплектов/Листов всего/план»;
  * `build_sheet_plan_table` — детальный план по листам (объединение
    ведомости и Витро по паре «комплект + номер листа») и правило даты
    позиции: плановая дата листа, иначе срок готовности комплекта;
  * `build_import_log_rows` — журнал загрузок (без "" в колонке «Строк»,
    патч 22.5); `norm_kit_rows` — нормализация шифров перед записью.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

import pandas as pd
from backend.src.domain.cde.vitro_core.plan_xlsx import (
    _kit_code_of,
    _norm_complex_code,
    is_valid_kit_code,
)
from backend.src.domain.cde.vitro_core.sheets import (
    dedup_document_rows,
    looks_like_rd_code,
)

# ---------------------------------------------------------------------------
#  Константы (визуальные цвета бубликов задаёт фронтенд)
# ---------------------------------------------------------------------------
KIT_STATUS_OPTIONS = [
    "Загружен в Витро",
    "Передан (вне Витро)",
    "Загружается (частично)",
    "План (не загружен)",
    "Только в Витро",
]

KIT_STATUS_PASSED = "Передан (вне Витро)"
GIS_KIT_PREFIX = "ГИС-РД-"

_REGISTRY_PDF_LEAF_RE = re.compile(r"^Р-\d+$")

OVERVIEW_COLUMNS = [
    "Дисциплина",
    "Раздел",
    "Шифр комплекта",
    "Наименование комплекта",
    "Общий статус",
    "Листов в Витро",
    "Листов (план)",
    "Срок готовности",
]

SHEET_PLAN_COLUMNS = [
    "Дисциплина",
    "Раздел",
    "Комплект(ы)",
    "Номер листа",
    "Шифр листа",
    "Наименование листа",
    "Плановая дата",
    "Фактическая дата",
    "Статус выдачи",
    "В ведомости",
    "Статус листа в Витро",
]

STATUS_ISSUED = "Выдан"
STATUS_PLANNED = "Планируется"

IN_PLAN_YES = "Да"
IN_PLAN_NO = "Нет"
IN_PLAN_KIT = "Да (комплект)"

_GROUP_MARK = "📁"
_TOTAL_MARK = "ИТОГО"

MAX_DETAIL_ROWS = 2000

_FILTER_EMPTY = {
    "disc": (),
    "section": (),
    "kits": (),
    "block_codes": (),
    "marka": "",
    "extra": {"kit_status": (), "only_dated": False},
}


# ---------------------------------------------------------------------------
#  Шифры и сопоставление plan_kits ↔ Витро
# ---------------------------------------------------------------------------
def _is_gis_kit(code) -> bool:
    """Патч 22.11: комплект ГИС по префиксу «ГИС-РД-» после нормализации."""
    return _norm_complex_code(code).startswith(GIS_KIT_PREFIX)


def _kit_matches_complex(kit_code, complex_code) -> bool:
    """Патч 22.15: сопоставление plan_kits.code ↔ documents.complex."""
    nk = _norm_complex_code(kit_code)
    nc = _norm_complex_code(complex_code)
    if not nk or not nc:
        return False
    # 1. Точное/нормализованное совпадение
    if nk == nc:
        return True
    # 2. (а) комплекс = шифр плана + пробел(ы) + не-шифровый хвост
    if (
        is_valid_kit_code(nk)
        and nc.startswith(nk)
        and len(nc) > len(nk)
        and nc[len(nk)] == " "
    ):
        tail = nc[len(nk):].lstrip(" ")
        if tail and not looks_like_rd_code(tail):
            return True
    # 3. (б) ГИС: база до «/» равна, дробь ровно с одной стороны
    if nk.startswith(GIS_KIT_PREFIX) and nc.startswith(GIS_KIT_PREFIX):
        kbase, kfrac, _ = nk.partition("/")
        cbase, cfrac, _ = nc.partition("/")
        if kbase and kbase == cbase:
            if kfrac and not cfrac and is_valid_kit_code(nk):
                return True
            if cfrac and not kfrac and is_valid_kit_code(nc):
                return True
    # 4. (в) близнецы: оба невалидны, различие только в точках
    if (
        not is_valid_kit_code(nk)
        and not is_valid_kit_code(nc)
        and nk.replace(".", "") == nc.replace(".", "")
    ):
        return True
    return False


def _vitro_claim_index(vitro_codes, plan_codes) -> dict[str, str]:
    """Патч 22.15: {шифр комплекса в Витро: шифр комплекта из plan_kits}."""
    plan_list = sorted({str(c or "").strip() for c in (plan_codes or []) if c})
    norm_to_plan: dict[str, str] = {}
    for p in plan_list:
        np_ = _norm_complex_code(p)
        if np_ and np_ not in norm_to_plan:
            norm_to_plan[np_] = p
    claims: dict[str, str] = {}
    rest: list[str] = []
    for cx in vitro_codes or []:
        ncx = _norm_complex_code(cx)
        if not ncx:
            continue
        p = norm_to_plan.get(ncx)
        if p:
            claims[str(cx)] = p
        else:
            rest.append(str(cx))
    claimed_norms = {_norm_complex_code(cx) for cx in claims}
    rest_plan = [p for p in plan_list if _norm_complex_code(p) not in claimed_norms]
    for cx in rest:
        for p in rest_plan:
            if _kit_matches_complex(p, cx):
                claims[cx] = p
                break
    return claims


def _is_pdf_document_leaf(leaf) -> bool:
    """Патч 22.17: документ — PDF (расширение .pdf или реестровый «Р-NNN»)."""
    name = str(leaf or "").strip()
    if not name:
        return False
    if name.lower().endswith(".pdf"):
        return True
    return bool(_REGISTRY_PDF_LEAF_RE.match(name))


# ---------------------------------------------------------------------------
#  Данные Витро из среза листов (порт SQL-запросов plan.py)
# ---------------------------------------------------------------------------
def _vitro_sheet_counts(sheet_rows) -> dict[str, int]:
    """{шифр комплекта: количество уникальных листов в Витро}."""
    counts: dict[str, int] = {}
    for r in dedup_document_rows(sheet_rows):
        code = str(r.get("complex") or "").strip()
        if code:
            counts[code] = counts.get(code, 0) + 1
    return counts


def _vitro_pdf_complex_codes(sheet_rows) -> frozenset[str]:
    """Патч 22.17: шифры комплексов, у которых есть хотя бы один PDF."""
    return frozenset(
        str(r.get("complex")).strip()
        for r in sheet_rows
        if str(r.get("complex") or "").strip()
        and _is_pdf_document_leaf(r.get("leaf"))
    )


def _vitro_sheet_status_counts(sheet_rows) -> dict[str, dict[str, int]]:
    """{шифр комплекта: {"A","B","C","other"}} — разбивка листов Витро."""
    counts: dict[str, dict[str, int]] = {}
    for r in dedup_document_rows(sheet_rows):
        code = str(r.get("complex") or "").strip()
        if not code:
            continue
        status_raw = str(r.get("status") or "").strip().upper()
        bucket = status_raw if status_raw in ("A", "B", "C") else "other"
        per = counts.setdefault(code, {"A": 0, "B": 0, "C": 0, "other": 0})
        per[bucket] += 1
    return counts


def _vitro_kit_meta(plan_kits_df, kits_rows, sheet_rows) -> dict[str, dict]:
    """{шифр: {name, discipline, section}} — справочник комплектов.

    Приоритет: 1) plan_kits; 2) complexes (cde_kits); 3) documents.
    """
    meta: dict[str, dict] = {}
    if plan_kits_df is not None and not plan_kits_df.empty:
        for _, r in plan_kits_df.iterrows():
            meta[str(r["code"])] = {
                "name": r.get("name") or "",
                "discipline": r.get("discipline") or "",
                "section": r.get("section") or "",
            }
    for r in kits_rows or []:
        code = str(r.get("code") or "")
        if not code:
            continue
        info = meta.setdefault(code, {"name": "", "discipline": "", "section": ""})
        if not info["name"]:
            info["name"] = r.get("name") or ""
        if not info["discipline"]:
            info["discipline"] = r.get("discipline") or ""
    for r in sheet_rows or []:
        code = str(r.get("complex") or "").strip()
        if not code:
            continue
        info = meta.setdefault(code, {"name": "", "discipline": "", "section": ""})
        disc = r.get("discipline") or ""
        sect = r.get("section") or ""
        if not info["discipline"] and disc:
            info["discipline"] = disc
        if not info["section"] and sect:
            info["section"] = sect
    return meta


# ---------------------------------------------------------------------------
#  Общая таблица комплектов
# ---------------------------------------------------------------------------
def build_overview(
    plan_kits_df: pd.DataFrame,
    drawings_df: pd.DataFrame,
    sheet_rows,
    kits_rows=None,
    include_vitro_only: bool = True,
) -> pd.DataFrame:
    """Одна строка = один комплект: план (ведомости) + Витро.

    Статус: «Загружен в Витро» / «Передан (вне Витро)» (ГИС без PDF) /
    «Загружается (частично)» / «План (не загружен)» / «Только в Витро».
    """
    if plan_kits_df is None:
        plan_kits_df = pd.DataFrame(
            columns=[
                "code", "name", "discipline", "section", "plan_status",
                "due_date", "due_comment", "updated_at", "updated_by",
            ]
        )
    if drawings_df is None:
        drawings_df = pd.DataFrame(columns=["kit_code", "qty"])

    sheet_rows = list(sheet_rows or [])
    vitro_counts = _vitro_sheet_counts(sheet_rows)

    plan_qty: dict[str, float] = {}
    if not drawings_df.empty:
        qty_num = pd.to_numeric(drawings_df["qty"], errors="coerce")
        qty_num = qty_num.mask(qty_num.isin([float("inf"), float("-inf")]))
        df_q = drawings_df.assign(qty=qty_num)
        plan_qty = (
            df_q.groupby("kit_code")["qty"].sum().fillna(0).to_dict()
        )

    plan_codes_valid = [
        r["code"]
        for _, r in plan_kits_df.iterrows()
        if is_valid_kit_code(r["code"])
    ] if not plan_kits_df.empty else []
    claims = _vitro_claim_index(vitro_counts.keys(), plan_codes_valid)
    sheets_for_plan: dict[str, int] = {}
    for cx, pc in claims.items():
        sheets_for_plan[pc] = (
            sheets_for_plan.get(pc, 0) + int(vitro_counts.get(cx, 0))
        )

    pdf_claims = _vitro_claim_index(
        sorted(_vitro_pdf_complex_codes(sheet_rows)), plan_codes_valid
    )
    plan_with_pdf = set(pdf_claims.values())

    rows = []
    if not plan_kits_df.empty:
        for _, r in plan_kits_df.iterrows():
            code = r["code"]
            if not is_valid_kit_code(code):
                continue
            sheets_vitro = int(sheets_for_plan.get(code, 0))
            in_vitro = sheets_vitro > 0
            sheets_plan = int(plan_qty.get(code, 0) or 0)
            if _is_gis_kit(code):
                status = (
                    "Загружен в Витро"
                    if code in plan_with_pdf
                    else KIT_STATUS_PASSED
                )
            elif in_vitro and sheets_plan > 0 and sheets_vitro < sheets_plan:
                status = "Загружается (частично)"
            elif in_vitro:
                status = "Загружен в Витро"
            else:
                status = "План (не загружен)"
            rows.append(
                {
                    "code": code,
                    "name": r.get("name") or "",
                    "discipline": r.get("discipline") or "",
                    "section": r.get("section") or "",
                    "plan_status": r.get("plan_status") or "",
                    "due_date": r.get("due_date") or None,
                    "sheets_vitro": sheets_vitro,
                    "sheets_plan": sheets_plan,
                    "status": status,
                    "in_vitro": in_vitro or status == KIT_STATUS_PASSED,
                    "updated_at": r.get("updated_at") or "",
                    "updated_by": r.get("updated_by") or "",
                }
            )

    if include_vitro_only:
        meta = _vitro_kit_meta(plan_kits_df, kits_rows, sheet_rows)
        claimed = set(claims)
        for code in sorted(vitro_counts):
            if code in claimed:
                continue
            if not is_valid_kit_code(code):
                continue
            info = meta.get(code, {})
            rows.append(
                {
                    "code": code,
                    "name": info.get("name", ""),
                    "discipline": info.get("discipline", ""),
                    "section": info.get("section", ""),
                    "plan_status": "",
                    "due_date": None,
                    "sheets_vitro": vitro_counts[code],
                    "sheets_plan": 0,
                    "status": "Только в Витро",
                    "in_vitro": True,
                    "updated_at": "",
                    "updated_by": "",
                }
            )

    if not rows:
        return pd.DataFrame(columns=["code"])

    return pd.DataFrame(rows).sort_values("code").reset_index(drop=True)


def _extract_2nd_block(complex_code) -> str:
    """Марка — 2-й блок шифра (АТ-РД-КЖ1-1-00 → КЖ1)."""
    if not complex_code:
        return ""
    parts = str(complex_code).split("-")
    return parts[2].strip().upper() if len(parts) >= 3 else ""


def _extract_4th_block(complex_code) -> str:
    """Расположение — 4-й блок шифра (АТ-РД-КЖ1-1-00 → 00)."""
    if not complex_code:
        return ""
    parts = str(complex_code).split("-")
    return parts[3].strip().upper() if len(parts) >= 4 else ""


def _apply_overview_filters(overview: pd.DataFrame, flt: dict) -> pd.DataFrame:
    """Стандартные фильтры + статус комплекта → к общей таблице."""
    if overview is None or overview.empty:
        return overview
    flt = flt or _FILTER_EMPTY
    out = overview
    if flt.get("disc"):
        out = out[out["discipline"].isin(flt["disc"])]
    if flt.get("section"):
        out = out[out["section"].isin(flt["section"])]
    if flt.get("kits"):
        out = out[out["code"].isin(flt["kits"])]
    if flt.get("block_codes"):
        blocks = out["code"].apply(_extract_4th_block)
        out = out[blocks.isin(flt["block_codes"])]
    if flt.get("marka"):
        m = str(flt["marka"]).strip().upper()
        if m:
            out = out[out["code"].apply(_extract_2nd_block) == m]
    kit_status = (flt.get("extra") or {}).get("kit_status", ())
    if kit_status:
        out = out[out["status"].isin(kit_status)]
    return out


def _apply_period_to_overview(df: pd.DataFrame, date_from, date_to) -> pd.DataFrame:
    """Период «с/по» → фильтр сводной таблицы по «Сроку готовности»."""
    if df is None or df.empty or not (date_from or date_to):
        return df
    out = df[df["due_date"].notna()]
    if out.empty:
        return out
    iso = out["due_date"].astype(str).str.slice(0, 10)
    if date_from:
        out = out[iso >= date_from.isoformat()]
    if date_to:
        out = out[iso <= date_to.isoformat()]
    return out


def plan_totals(overview_filtered: pd.DataFrame) -> dict[str, int]:
    """Сводные числа для бубликов (без учёта периода)."""
    keys = (
        "kits_total",
        "kits_loaded",
        "kits_passed",
        "kits_plan",
        "sheets_total",
        "sheets_vitro",
        "sheets_plan",
        "sheets_excess",
        "sheets_remaining",
        "sheets_done",
    )
    if overview_filtered is None or overview_filtered.empty:
        return {k: 0 for k in keys}
    n_total = len(overview_filtered)
    n_passed = int((overview_filtered["status"] == KIT_STATUS_PASSED).sum())
    n_loaded = int(overview_filtered["in_vitro"].astype(bool).sum()) - n_passed
    sheets_vitro = int(overview_filtered["sheets_vitro"].astype(int).sum())
    sheets_plan = int(overview_filtered["sheets_plan"].astype(int).sum())
    sheets_total = max(sheets_vitro, sheets_plan)
    sheets_excess = max(0, sheets_vitro - sheets_plan)
    sheets_remaining = max(0, sheets_plan - sheets_vitro)
    return {
        "kits_total": n_total,
        "kits_loaded": n_loaded,
        "kits_passed": n_passed,
        "kits_plan": n_total - n_loaded - n_passed,
        "sheets_total": sheets_total,
        "sheets_vitro": sheets_vitro,
        "sheets_plan": sheets_plan,
        "sheets_excess": sheets_excess,
        "sheets_remaining": sheets_remaining,
        "sheets_done": sheets_total - sheets_remaining,
    }


def overview_display_rows(
    df: pd.DataFrame, include_vitro_only: bool = True
) -> list[dict[str, Any]]:
    """Общая таблица → строки API (включая заголовки групп и ИТОГО)."""
    del include_vitro_only
    if df is None or df.empty:
        return []

    def _sort_key(val: str) -> tuple[int, str]:
        v = str(val or "")
        return (1, "") if v == "" else (0, v)

    groups: list[tuple[str, str, pd.DataFrame]] = []
    for (disc, sect), sub in df.groupby(
        ["discipline", "section"], dropna=False, sort=True
    ):
        groups.append((str(disc or ""), str(sect or ""), sub))
    groups.sort(key=lambda g: (_sort_key(g[0]), _sort_key(g[1])))

    out_rows: list[dict[str, Any]] = []
    sum_vitro = sum_plan = 0
    total_kits = 0
    for disc, sect, sub in groups:
        disc_label = disc if disc else "— без дисциплины"
        sect_label = sect if sect else "— без раздела"
        out_rows.append(
            {
                "kind": "group",
                "code": f"{_GROUP_MARK} {disc_label} · {sect_label}",
                "name": f"комплектов: {len(sub)}",
                "discipline": disc_label,
                "section": sect_label,
                "status": "",
                "sheets_vitro": int(sub["sheets_vitro"].astype(int).sum()),
                "sheets_plan": int(sub["sheets_plan"].astype(int).sum()),
                "due_date": None,
                "in_vitro": False,
                "updated_at": "",
                "updated_by": "",
            }
        )
        for _, r in sub.iterrows():
            total_kits += 1
            sum_vitro += int(r["sheets_vitro"])
            sum_plan += int(r["sheets_plan"])
            out_rows.append(
                {
                    "kind": "kit",
                    "code": r["code"],
                    "name": r["name"] or "",
                    "discipline": str(r["discipline"] or ""),
                    "section": str(r["section"] or ""),
                    "status": r["status"] or "",
                    "sheets_vitro": int(r["sheets_vitro"]),
                    "sheets_plan": int(r["sheets_plan"]),
                    "due_date": _iso_to_date(r["due_date"]),
                    "in_vitro": bool(r["in_vitro"]),
                    "updated_at": r.get("updated_at") or "",
                    "updated_by": r.get("updated_by") or "",
                }
            )
    out_rows.append(
        {
            "kind": "total",
            "code": _TOTAL_MARK,
            "name": f"всего комплектов: {total_kits}",
            "discipline": "",
            "section": "",
            "status": "",
            "sheets_vitro": sum_vitro,
            "sheets_plan": sum_plan,
            "due_date": None,
            "in_vitro": False,
            "updated_at": "",
            "updated_by": "",
        }
    )
    return out_rows


# ---------------------------------------------------------------------------
#  Детальный план по листам
# ---------------------------------------------------------------------------
def _norm_sheet_no(value) -> str:
    return _norm_complex_code(value)


def _iso_to_date(v) -> date | None:
    """'YYYY-MM-DD[...]' / datetime.date → date; иначе None."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _full_sheet_codes(df: pd.DataFrame) -> pd.Series:
    """Полный шифр листа = шифр комплекта + номер листа."""
    kit = df["Комплект(ы)"].fillna("").astype(str).str.strip()
    no = df["sheet_no"].fillna("").astype(str).str.strip()
    return kit.where(no == "", kit + "-" + no)


def _vitro_sheet_rows(sheet_rows) -> list[dict]:
    """Уникальные листы Витро для детального плана."""
    return dedup_document_rows(sheet_rows)


def _vitro_plan_claims(plan_kits_df, sheet_rows) -> dict[str, str]:
    """Индекс зачёта «шифр Витро → шифр комплекта плана»."""
    plan_codes: list[str] = []
    if plan_kits_df is not None and not plan_kits_df.empty:
        plan_codes = [
            str(r["code"])
            for _, r in plan_kits_df.iterrows()
            if is_valid_kit_code(r["code"])
        ]
    complexes = sorted(
        {
            str(r.get("complex") or "").strip()
            for r in _vitro_sheet_rows(sheet_rows)
            if r.get("complex")
        }
    )
    return _vitro_claim_index(complexes, plan_codes)


def position_date(planned_date, due_date) -> str | None:
    """Правило даты позиции (7.4): плановая дата листа, иначе срок комплекта.

    Возвращает ISO-строку/строку из источника или None.
    """
    if planned_date is not None and str(planned_date).strip() != "":
        try:
            if not pd.isna(planned_date):
                return planned_date
        except (TypeError, ValueError):
            return planned_date
    if due_date is not None and str(due_date).strip() != "":
        try:
            if not pd.isna(due_date):
                return due_date
        except (TypeError, ValueError):
            return due_date
    return None


def build_sheet_plan_table(
    overview_filtered: pd.DataFrame,
    drawings_df: pd.DataFrame,
    sheet_rows,
    plan_kits_df: pd.DataFrame,
    flt: dict | None = None,
    date_from=None,
    date_to=None,
) -> pd.DataFrame:
    """Таблица Б: полное объединение ведомости чертежей и Витро."""
    flt = flt or _FILTER_EMPTY
    if overview_filtered is None or overview_filtered.empty:
        return pd.DataFrame(columns=SHEET_PLAN_COLUMNS)
    if drawings_df is None:
        drawings_df = pd.DataFrame(
            columns=[
                "kit_code", "sheet_no", "title", "discipline", "section",
                "qty", "planned_date",
            ]
        )

    drawings = drawings_df
    ov = overview_filtered[
        ["code", "status", "due_date", "discipline", "section"]
    ].rename(
        columns={"discipline": "kit_discipline", "section": "kit_section"}
    )

    header_only: set[str] = set()
    if not drawings.empty:
        df_dwg = drawings.merge(
            ov, left_on="kit_code", right_on="code", how="inner"
        ).rename(
            columns={
                "kit_code": "Комплект(ы)",
                "title": "Наименование листа",
                "discipline": "dwg_discipline",
                "section": "dwg_section",
            }
        ).drop(columns=["code"])
        df_dwg["sheet_no"] = df_dwg["sheet_no"].fillna("")
        df_dwg["planned_date"] = df_dwg.get("planned_date")
        df_dwg["_no_norm"] = df_dwg["sheet_no"].astype(str).map(_norm_sheet_no)
        kits_with_sheets = set(
            df_dwg.loc[df_dwg["_no_norm"] != "", "Комплект(ы)"]
        )
        header_only = set(df_dwg["Комплект(ы)"]) - kits_with_sheets
        df_dwg = (
            df_dwg[df_dwg["_no_norm"] != ""].drop(columns=["_no_norm"]).copy()
        )
        df_dwg["В ведомости"] = IN_PLAN_YES
    else:
        df_dwg = pd.DataFrame(
            columns=[
                "Комплект(ы)", "Наименование листа", "dwg_discipline",
                "dwg_section", "sheet_no", "planned_date", "due_date",
                "kit_discipline", "kit_section", "status", "В ведомости",
            ]
        )

    claims = _vitro_plan_claims(plan_kits_df, sheet_rows)
    valid_codes = set(overview_filtered["code"])

    def _kit_of(complex_code) -> str | None:
        cx = str(complex_code or "").strip()
        if cx in claims:
            return claims[cx]
        return cx if cx in valid_codes else None

    vitro_rows = _vitro_sheet_rows(sheet_rows)
    if vitro_rows:
        df_vitro = pd.DataFrame(vitro_rows)
        if "complex" not in df_vitro.columns:
            df_vitro["complex"] = ""
        df_vitro["Комплект(ы)"] = df_vitro["complex"].map(_kit_of)
        df_vitro = df_vitro[df_vitro["Комплект(ы)"].notna()].copy()
    else:
        df_vitro = pd.DataFrame()

    if not df_vitro.empty:
        df_vitro = df_vitro.rename(
            columns={
                "sheet_number": "sheet_no",
                "name": "Наименование листа",
                "status": "doc_status",
            }
        )
        df_vitro = df_vitro.merge(
            ov.rename(columns={"code": "Комплект(ы)"})[
                ["Комплект(ы)", "status", "kit_discipline", "kit_section"]
            ],
            on="Комплект(ы)",
            how="left",
        )
        df_vitro["dwg_discipline"] = ""
        df_vitro["dwg_section"] = ""
        df_vitro["planned_date"] = None
        df_vitro["due_date"] = None
        df_vitro["fact_date"] = df_vitro["status_date"]
        df_vitro["В ведомости"] = df_vitro["Комплект(ы)"].apply(
            lambda c: IN_PLAN_KIT if c in header_only else IN_PLAN_NO
        )
        df_vitro["sheet_no"] = df_vitro["sheet_no"].fillna("")
    else:
        df_vitro = pd.DataFrame(
            columns=[
                "Комплект(ы)", "sheet_no", "Наименование листа", "doc_status",
                "fact_date", "planned_date", "due_date", "dwg_discipline",
                "dwg_section", "kit_discipline", "kit_section", "status",
                "В ведомости",
            ]
        )

    def _pair_keys(frame: pd.DataFrame) -> pd.Series:
        kit = frame["Комплект(ы)"].fillna("").astype(str).str.strip()
        no = frame["sheet_no"].fillna("").astype(str).map(_norm_sheet_no)
        keys = kit + "|" + no
        blank = no == ""
        if bool(blank.any()):
            uniq = pd.Series(
                [f"~{i}" for i in range(len(frame))], index=frame.index
            )
            keys = keys.where(~blank, other=uniq)
        return keys

    if not df_dwg.empty:
        df_dwg["_key"] = _pair_keys(df_dwg)
    if not df_vitro.empty:
        df_vitro["_key"] = _pair_keys(df_vitro)
        if "status_date" in df_vitro.columns:
            df_vitro = (
                df_vitro.sort_values("status_date", na_position="first")
                .drop_duplicates("_key", keep="last")
            )
        else:
            df_vitro = df_vitro.drop_duplicates("_key", keep="last")

    if not df_dwg.empty and not df_vitro.empty:
        df_dwg = df_dwg.merge(
            df_vitro[
                ["_key", "doc_status", "status_date", "Наименование листа"]
            ].rename(
                columns={
                    "status_date": "fact_date",
                    "Наименование листа": "vitro_name",
                }
            ),
            on="_key",
            how="left",
        )
    else:
        df_dwg["doc_status"] = ""
        df_dwg["fact_date"] = None
        df_dwg["vitro_name"] = ""

    if df_vitro.empty or df_dwg.empty:
        df_new = df_vitro.copy()
    else:
        df_new = df_vitro[
            ~df_vitro["_key"].isin(set(df_dwg["_key"]))
        ].copy()
    if not df_new.empty:
        df_new["vitro_name"] = ""

    common_cols = [
        "Комплект(ы)", "sheet_no", "Наименование листа", "planned_date",
        "due_date", "doc_status", "fact_date", "dwg_discipline",
        "dwg_section", "kit_discipline", "kit_section", "status",
        "В ведомости", "vitro_name",
    ]
    frames = []
    for frame in (df_dwg, df_new):
        if frame is None or frame.empty:
            continue
        part = frame.copy()
        for col in common_cols:
            if col not in part.columns:
                part[col] = (
                    None
                    if col in ("planned_date", "due_date", "fact_date")
                    else ""
                )
        frames.append(part[common_cols])
    if not frames:
        return pd.DataFrame(columns=SHEET_PLAN_COLUMNS)
    df = pd.concat(frames, ignore_index=True)

    df["Наименование листа"] = df["Наименование листа"].fillna("").astype(str)
    empty_name = df["Наименование листа"].str.strip() == ""
    if bool(empty_name.any()):
        df.loc[empty_name, "Наименование листа"] = (
            df.loc[empty_name, "vitro_name"].fillna("").astype(str)
        )

    kit_disc = df["kit_discipline"].fillna("").astype(str)
    kit_sect = df["kit_section"].fillna("").astype(str)
    row_disc = df["dwg_discipline"].fillna("").astype(str)
    row_sect = df["dwg_section"].fillna("").astype(str)
    df["Дисциплина"] = row_disc.where(row_disc != "", kit_disc)
    df["Раздел"] = row_sect.where(row_sect != "", kit_sect)

    if flt.get("disc"):
        df = df[df["Дисциплина"].isin(flt["disc"])]
    if flt.get("section"):
        df = df[df["Раздел"].isin(flt["section"])]
    if flt.get("kits"):
        df = df[df["Комплект(ы)"].isin(flt["kits"])]
    if flt.get("block_codes"):
        blocks = df["Комплект(ы)"].apply(_extract_4th_block)
        df = df[blocks.isin(flt["block_codes"])]
    if flt.get("marka"):
        m = str(flt["marka"]).strip().upper()
        if m:
            df = df[df["Комплект(ы)"].apply(_extract_2nd_block) == m]
    kit_status = (flt.get("extra") or {}).get("kit_status", ())
    if kit_status:
        df = df[df["status"].isin(kit_status)]

    # Дата позиции: плановая дата листа, иначе срок готовности комплекта
    df["_date"] = [
        position_date(p, d)
        for p, d in zip(
            df["planned_date"].tolist(), df["due_date"].tolist(), strict=True
        )
    ]

    only_dated = (flt.get("extra") or {}).get("only_dated", False)
    if only_dated:
        df = df[df["_date"].notna()]

    if date_from or date_to:
        df = df[df["_date"].notna()]
        if date_from:
            iso = df["_date"].astype(str).str.slice(0, 10)
            df = df[iso >= date_from.isoformat()]
        if date_to:
            iso = df["_date"].astype(str).str.slice(0, 10)
            df = df[iso <= date_to.isoformat()]

    if df.empty:
        return pd.DataFrame(columns=SHEET_PLAN_COLUMNS)

    fact = df["fact_date"].apply(_iso_to_date)

    def _issue_status(d) -> str:
        if d is None:
            return STATUS_PLANNED
        try:
            if pd.isna(d):
                return STATUS_PLANNED
        except (TypeError, ValueError):
            pass
        return STATUS_ISSUED

    out = pd.DataFrame(
        {
            "Дисциплина": df["Дисциплина"],
            "Раздел": df["Раздел"],
            "Комплект(ы)": df["Комплект(ы)"],
            "Номер листа": df["sheet_no"].fillna("").astype(str).str.strip(),
            "Шифр листа": _full_sheet_codes(df),
            "Наименование листа": df["Наименование листа"].fillna(""),
            "Плановая дата": df["_date"].apply(_iso_to_date),
            "Фактическая дата": fact,
            "Статус выдачи": fact.map(_issue_status),
            "В ведомости": df["В ведомости"].fillna(IN_PLAN_NO).astype(str),
            "Статус листа в Витро": df["doc_status"].fillna("").astype(str),
        }
    )
    out = out.sort_values(
        ["Дисциплина", "Раздел", "Комплект(ы)", "Номер листа"]
    ).reset_index(drop=True)
    return out


def period_label(date_from, date_to) -> str:
    """Человекочитаемая подпись периода для выгрузки."""
    if date_from or date_to:
        return (
            f"{date_from.strftime('%d.%m.%Y') if date_from else '…'} — "
            f"{date_to.strftime('%d.%m.%Y') if date_to else '…'}"
        )
    return "все даты"


# ---------------------------------------------------------------------------
#  Журнал загрузок и нормализация шифров (7.1, патч 22.5)
# ---------------------------------------------------------------------------
def build_import_log_rows(rows) -> pd.DataFrame:
    """Строки журнала загрузок из выборки cde_plan_upload_log.

    Пустое/нечисловое «Строк» → пропуск (Int64), а не "" (иначе
    ArrowInvalid при рендере/выгрузке — патч 22.5).
    """
    data = []
    for r in rows or []:
        r = r if isinstance(r, dict) else dict(r)
        ev = r.get("event") or r.get("kind") or ""
        rows_val = r.get("rows")
        data.append(
            {
                "Дата (МСК)": r.get("timestamp") or r.get("uploaded_at") or "",
                "Событие": (
                    "Очистка плана"
                    if ev == "plan_clear"
                    else "Загрузка ведомости"
                ),
                "Строк": rows_val if rows_val else None,
                "Статус": r.get("status") or "OK",
                "Сообщение": str(r.get("message") or "").replace("\n", " · "),
            }
        )
    if data:
        df = pd.DataFrame(data)
        vals = pd.to_numeric(df["Строк"], errors="coerce")
        vals = vals.where(vals.isna() | (vals % 1 == 0))
        df["Строк"] = vals.astype("Int64")
        return df
    return pd.DataFrame(
        columns=["Дата (МСК)", "Событие", "Строк", "Статус", "Сообщение"]
    )


def norm_kit_rows(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Нормализация и валидация шифров перед записью в plan_kits."""
    out: list[dict] = []
    dropped: list[str] = []
    for r in rows or []:
        code = _kit_code_of(r.get("code"))
        if not code:
            dropped.append(str(r.get("code") or ""))
            continue
        out.append(dict(r, code=code))
    warns: list[str] = []
    if dropped:
        examples = "; ".join(f"«{d[:40]}»" for d in dropped[:3])
        more = " …" if len(dropped) > 3 else ""
        warns.append(
            f"Отброшено строк с некорректным шифром комплекта: "
            f"{len(dropped)} ({examples}{more})."
        )
    return out, warns
