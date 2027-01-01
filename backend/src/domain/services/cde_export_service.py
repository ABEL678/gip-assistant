"""CDE-tracker: экспорт отчётов Excel/PDF (этап 8, change cde-tracker).

Порт раздела «Экспорт» vitro-tracker (`vitro/ui/export.py`) без Streamlit и
SQLite: данные приходят из репозитория проекта через сервисный слой, фильтры —
тот же `CdeCommentFilters`, что у страниц («единый источник» данных).

Состав:
  * `ExportError` — некорректная комбинация фильтров (HTTP 400);
  * `CdeExportService` — выгрузки:
      - замечания по фильтрам (Excel/PDF);
      - сводка по дисциплинам / комплектам (Excel/PDF);
      - аналитика (авторы, динамика, топ просрочек) (Excel/PDF);
      - форматированный XLSX по дисциплинам (`xlsx_builder`, гиперссылки,
        условное форматирование, выпадающие списки категорий);
  * `build_pdf_bytes` — PDF через `pdf_builder` (кириллица, DejaVu Sans);
  * `df_to_xlsx` — простая таблица DataFrame → XLSX (стили, ширины колонок).
"""

from __future__ import annotations

import io
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from backend.src.domain.cde.vitro_core import exclusions
from backend.src.domain.cde.vitro_core.disciplines import discipline_name
from backend.src.domain.cde.vitro_core.filename_utils import export_filename
from backend.src.domain.cde.vitro_core.pdf_builder import build_pdf
from backend.src.domain.cde.vitro_core.sheets import unique_vitro_sheets
from backend.src.domain.cde.vitro_core.time_utils import db_to_msk_text
from backend.src.domain.cde.vitro_core.xlsx_builder import (
    CAT_1,
    CAT_2,
    CAT_3,
    CAT_4,
    build_all_files,
)
from backend.src.domain.services.cde_analytics_service import CdeAnalyticsService
from backend.src.domain.services.cde_catalog_service import DataCatalogService
from backend.src.domain.services.cde_query_service import (
    CdeCatalogQueryService,
    CdeCommentFilters,
)

#: Статусы замечаний (расширенный список для экспорта — с «Закрыто» и
#: «Аннулировано», как в «Выгрузке замечаний» vitro).
EXPORT_STATUSES = (
    "Новое",
    "Принято в работу",
    "Не принято",
    "К обсуждению",
    "Исполнено",
    "Выполнено",
    "Закрыто",
    "Аннулировано",
)

OUR_FLAGS = (
    "new_overdue",
    "new_in_progress",
    "in_work_overdue",
    "in_work_in_progress",
    "rejected_overdue",
    "rejected_in_progress",
    "discussion_overdue",
    "discussion_in_progress",
)
WAITING_FLAGS = (
    "waiting_customer",
    "waiting_customer_overdue",
    "waiting_customer_ontime",
)

_HEADER_FILL = PatternFill("solid", fgColor="0070C0")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
_HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
_THIN = Side(style="thin", color="808080")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_WRAP = Alignment(wrap_text=True, vertical="top")

XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
PDF_MIME = "application/pdf"
MAX_PDF_ROWS = 500


class ExportError(ValueError):
    """Некорректная комбинация фильтров/параметров экспорта (HTTP 400)."""


# ---------------------------------------------------------------------------
#  Форматирование DataFrame → XLSX
# ---------------------------------------------------------------------------
def _norm_cell(value) -> Any:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if hasattr(value, "isoformat") and not isinstance(value, (list, dict)):
        try:
            return value.isoformat()[:19].replace("T", " ")
        except (AttributeError, TypeError, ValueError):
            return str(value)
    if isinstance(value, (int, float, str, bool)):
        return value
    return str(value)


def df_to_xlsx(
    df: pd.DataFrame, sheet_name: str = "Данные"
) -> bytes:
    """DataFrame → XLSX с шапкой и ширинами колонок (порт `_df_to_xlsx`)."""
    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_name or "Данные")[:31]
    columns = [str(c) for c in df.columns]
    for i, name in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=i, value=name)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = _HEADER_ALIGN
        cell.border = _BORDER
    for r_idx, row in enumerate(df.itertuples(index=False), start=2):
        for c_idx, value in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=_norm_cell(value))
            cell.border = _BORDER
            cell.alignment = _WRAP
    for i, name in enumerate(columns, start=1):
        lengths = [len(name)]
        if len(df):
            lengths.append(
                int(df.iloc[:, i - 1].astype(str).str.len().max() or 0)
            )
        ws.column_dimensions[get_column_letter(i)].width = min(
            max(lengths) + 2, 60
        )
    ws.freeze_panes = "A2"
    if len(df):
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(df) + 1}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pdf_bytes(
    title: str,
    df: pd.DataFrame,
    subtitle: str = "",
    max_rows: int = MAX_PDF_ROWS,
) -> bytes:
    """PDF из DataFrame (кириллица через DejaVu Sans, порт `build_pdf`)."""
    return build_pdf(title, df, subtitle=subtitle, max_rows=max_rows)


# ---------------------------------------------------------------------------
#  Помощники данных
# ---------------------------------------------------------------------------
def _is_closed(st: Any) -> bool:
    return str(st or "").strip().upper() in ("ЗАКРЫТО", "ВЫПОЛНЕНО")


def _is_annulled(st: Any) -> bool:
    return str(st or "").strip().upper() == "АННУЛИРОВАНО"


def _active_flags(rows: list) -> list:
    return [r for r in rows if r.category_flag != "abandoned"]


def _flt_wants_closed(f: CdeCommentFilters) -> bool:
    want = {s.strip().upper() for s in f.remark_statuses}
    return bool(want & {"ЗАКРЫТО", "ВЫПОЛНЕНО", "АННУЛИРОВАНО"})


class CdeExportService:
    """Экспорт отчётов CDE-tracker: данные и фильтры — как у страниц."""

    def __init__(
        self,
        catalog_service: DataCatalogService | None = None,
        query_service: CdeCatalogQueryService | None = None,
    ) -> None:
        self._catalog = catalog_service or DataCatalogService()
        self._query = query_service or CdeCatalogQueryService(self._catalog)
        self._analytics = CdeAnalyticsService(self._catalog, self._query)

    # ---------- Загрузка среза ----------

    async def _load(self, repo) -> tuple[list[dict], list[dict], list[dict]]:
        sheets = [s.as_dict() for s in await repo.load_sheets()]
        comments = [c.as_dict() for c in await repo.load_comments()]
        kits = [k.as_dict() for k in await repo.load_kits()]
        return sheets, comments, kits

    def _rows(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
    ) -> list:
        rows = self._catalog.build_catalog(sheets, comments)
        return self._query.filter_rows(rows, filters)

    # ---------- 8.1./8.2. Выгрузка замечаний ----------

    def comments_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
        *,
        limit: int = 20000,
    ) -> pd.DataFrame:
        """Отфильтрованные замечания (колонки как в vitro «Выгрузка замечаний»)."""
        if limit < 1 or limit > 100_000:
            raise ExportError("Некорректный лимит строк: 1–100000")
        rows = self._rows(sheets, comments, filters)
        ordered = sorted(
            rows,
            key=lambda r: (
                str(r.discipline or ""),
                str(r.complex or ""),
                str(r.sheet or ""),
                int(r.id),
            ),
        )[:limit]
        records = [
            {
                "ID": r.id,
                "Дисциплина": r.discipline or "",
                "Раздел": r.section or "",
                "Комплект": r.complex or "",
                "Лист": (r.sheet_raw or "").replace(".pdf", "").replace(".PDF", ""),
                "Название листа": r.sheet_name or "",
                "Замечание": r.comment or "",
                "Статус": r.status or "",
                "Автор": r.author or "",
                "Создано": r.created or "",
                "Наш ответ": r.fix_date or "",
                "Категория": r.category or "",
                "Дней в работе": r.days_overdue_work,
                "Дней на стороне заказчика": r.days_waiting_customer,
            }
            for r in ordered
        ]
        df = pd.DataFrame(records)
        if not df.empty:
            for col in ("Создано", "Наш ответ"):
                df[col] = db_to_msk_text(df[col].astype("string")).astype(str)
        return df

    # ---------- Сводки ----------

    def discipline_summary_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters | None = None,
    ) -> pd.DataFrame:
        filters = filters or CdeCommentFilters()
        sheet_by_id = {
            int(s["id"]): s for s in sheets if s.get("id") is not None
        }
        filtered_sheets = [
            s
            for s in sheets
            if self._analytics._sheet_passes_filters(s, filters)
        ]
        kept = unique_vitro_sheets(filtered_sheets)
        by_disc_docs: dict[str, set] = defaultdict(set)
        by_disc_sheets: dict[str, int] = defaultdict(int)
        for d in kept:
            disc = str(d.get("discipline") or "").strip()
            if not disc:
                continue
            by_disc_docs[disc].add(str(d.get("complex") or ""))
            by_disc_sheets[disc] += 1

        total: dict[str, int] = defaultdict(int)
        closed: dict[str, int] = defaultdict(int)
        annulled: dict[str, int] = defaultdict(int)
        for c in comments:
            doc = sheet_by_id.get(int(c.get("doc_id", -1)))
            if doc is None:
                continue
            if not self._analytics._sheet_passes_filters(doc, filters):
                continue
            if not self._analytics._comment_passes_status(c, filters):
                continue
            disc = str(doc.get("discipline") or "").strip()
            if not disc:
                continue
            total[disc] += 1
            if _is_closed(c.get("status")):
                closed[disc] += 1
            elif _is_annulled(c.get("status")):
                annulled[disc] += 1

        rows = self._rows(sheets, comments, filters)
        active = _active_flags(rows)
        act: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "active_total": 0,
                "ours": 0,
                "waiting": 0,
                "chronic": 0,
                "closed_doc": 0,
                "cat_1": 0,
                "cat_2": 0,
                "cat_3": 0,
                "cat_4": 0,
                "cat_none": 0,
            }
        )
        for r in active:
            disc = str(r.discipline or "").strip()
            item = act[disc]
            item["active_total"] += 1
            if r.category_flag in OUR_FLAGS:
                item["ours"] += 1
            elif r.category_flag in WAITING_FLAGS:
                item["waiting"] += 1
            elif r.category_flag == "waiting_customer_chronic":
                item["chronic"] += 1
            elif r.category_flag == "closed_by_doc_status":
                item["closed_doc"] += 1
            cat = str(r.category or "").strip()
            if cat == CAT_1:
                item["cat_1"] += 1
            elif cat == CAT_2:
                item["cat_2"] += 1
            elif cat == CAT_3:
                item["cat_3"] += 1
            elif cat == CAT_4:
                item["cat_4"] += 1
            elif not cat:
                item["cat_none"] += 1

        disciplines = sorted(
            set(by_disc_sheets) | set(total) | set(act)
        )
        out = []
        for disc in disciplines:
            a = act[disc]
            tot = total.get(disc, 0)
            cl = closed.get(disc, 0)
            an = annulled.get(disc, 0)
            at = a["active_total"]
            out.append(
                {
                    "Код": disc,
                    "Наименование": discipline_name(disc),
                    "Комплектов": len(by_disc_docs.get(disc, set())),
                    "Листов": by_disc_sheets.get(disc, 0),
                    "Всего замечаний": tot,
                    "Закрыто": cl,
                    "Аннулировано": an,
                    "Активных": at,
                    "АТП ТЛП": a["ours"],
                    "Ждут заказчика": a["waiting"],
                    "Хроника": a["chronic"],
                    "Учтено A/B": a["closed_doc"],
                    "Принято": a["cat_1"],
                    "Формальное": a["cat_2"],
                    "Доп.треб.": a["cat_3"],
                    "Не принято": a["cat_4"],
                    "Без категории": a["cat_none"],
                    "% закрыто": round(cl / tot * 100, 1) if tot else 0.0,
                    "% разбора": round((at - a["cat_none"]) / at * 100, 1)
                    if at
                    else 0.0,
                }
            )
        return pd.DataFrame(out)

    def complex_summary_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters | None = None,
    ) -> pd.DataFrame:
        filters = filters or CdeCommentFilters()
        sheet_by_id = {
            int(s["id"]): s for s in sheets if s.get("id") is not None
        }
        filtered_sheets = [
            s
            for s in sheets
            if self._analytics._sheet_passes_filters(s, filters)
        ]
        kept = unique_vitro_sheets(filtered_sheets)
        docs_by_complex: dict[str, list] = defaultdict(list)
        for d in kept:
            cx = str(d.get("complex") or "").strip()
            if cx:
                docs_by_complex[cx].append(d)

        total: dict[str, int] = defaultdict(int)
        closed: dict[str, int] = defaultdict(int)
        annulled: dict[str, int] = defaultdict(int)
        for c in comments:
            doc = sheet_by_id.get(int(c.get("doc_id", -1)))
            if doc is None:
                continue
            if not self._analytics._sheet_passes_filters(doc, filters):
                continue
            if not self._analytics._comment_passes_status(c, filters):
                continue
            cx = str(doc.get("complex") or "").strip()
            if not cx:
                continue
            total[cx] += 1
            if _is_closed(c.get("status")):
                closed[cx] += 1
            elif _is_annulled(c.get("status")):
                annulled[cx] += 1

        rows = self._rows(sheets, comments, filters)
        active = _active_flags(rows)
        act: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "active_total": 0,
                "ours": 0,
                "waiting": 0,
                "chronic": 0,
                "closed_doc": 0,
                "cat_1": 0,
                "cat_2": 0,
                "cat_3": 0,
                "cat_4": 0,
                "cat_none": 0,
            }
        )
        for r in active:
            cx = str(r.complex or "").strip()
            item = act[cx]
            item["active_total"] += 1
            if r.category_flag in OUR_FLAGS:
                item["ours"] += 1
            elif r.category_flag in WAITING_FLAGS:
                item["waiting"] += 1
            elif r.category_flag == "waiting_customer_chronic":
                item["chronic"] += 1
            elif r.category_flag == "closed_by_doc_status":
                item["closed_doc"] += 1
            cat = str(r.category or "").strip()
            if cat == CAT_1:
                item["cat_1"] += 1
            elif cat == CAT_2:
                item["cat_2"] += 1
            elif cat == CAT_3:
                item["cat_3"] += 1
            elif cat == CAT_4:
                item["cat_4"] += 1
            elif not cat:
                item["cat_none"] += 1

        info: dict[str, dict] = {}
        for s in sheets:
            cx = str(s.get("complex") or "").strip()
            if not cx:
                continue
            entry = info.setdefault(
                cx,
                {
                    "discipline": str(s.get("discipline") or "").strip(),
                    "name": "",
                },
            )
            if not entry["name"] and s.get("name") and not docs_by_complex.get(cx):
                pass
        out = []
        for cx in sorted(set(docs_by_complex) | set(total) | set(act)):
            docs = docs_by_complex.get(cx, [])
            a = act[cx]
            tot = total.get(cx, 0)
            cl = closed.get(cx, 0)
            an = annulled.get(cx, 0)
            disc = info.get(cx, {}).get("discipline", "")
            statuses = [
                str(d.get("status") or "").strip().upper() for d in docs
            ]
            doc_a = sum(1 for st in statuses if st == "A")
            doc_b = sum(1 for st in statuses if st == "B")
            doc_c = sum(1 for st in statuses if st == "C")
            doc_info = sum(1 for st in statuses if st == "И")
            doc_other = len(docs) - doc_a - doc_b - doc_c - doc_info
            at = a["active_total"]
            out.append(
                {
                    "Дисциплина": disc,
                    "Комплект": cx,
                    "Наименование": "",
                    "ВСЕГО": tot,
                    "ОСТАЛОСЬ": at,
                    "ЗАКРЫТО": cl,
                    "АННУЛИРОВАНО": an,
                    "% ВЫПОЛНЕНИЯ (замечания)": round(cl / tot * 100, 1)
                    if tot
                    else 0.0,
                    "Всего листов": len(docs),
                    "A": doc_a,
                    "B": doc_b,
                    "C": doc_c,
                    "И": doc_info,
                    "Другой": doc_other,
                    "% ГОТОВНОСТИ (листы)": round(
                        (doc_a + doc_b + doc_info) / len(docs) * 100, 1
                    )
                    if docs
                    else 0.0,
                    "Принято": a["cat_1"],
                    "Формальное": a["cat_2"],
                    "Доп.треб.": a["cat_3"],
                    "Не принято": a["cat_4"],
                    "Без категории": a["cat_none"],
                    "% разбора": round((at - a["cat_none"]) / at * 100, 1)
                    if at
                    else 0.0,
                }
            )
        return pd.DataFrame(out)

    # ---------- Аналитика ----------

    def dynamics_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
    ) -> pd.DataFrame:
        """Динамика по месяцам (формы замечаний/ответов/закрытий)."""
        data = self._catalog.build_catalog(sheets, comments)
        rows = self._query.filter_rows(data, filters)
        by_month: dict[str, dict[str, int]] = defaultdict(
            lambda: {"issued": 0, "done": 0, "closed": 0}
        )
        for r in rows:
            created = str(r.created or "")[:7]
            if len(created) == 7:
                by_month[created]["issued"] += 1
            fix = str(r.fix_date or "")[:7]
            if len(fix) == 7:
                st = str(r.status or "").strip()
                if st == "Выполнено":
                    by_month[fix]["done"] += 1
                elif st == "Закрыто":
                    by_month[fix]["closed"] += 1
        out = [
            {
                "Месяц": month,
                "Выдано": v["issued"],
                "Выполнено": v["done"],
                "Закрыто заказчиком": v["closed"],
                "Баланс (наш)": v["issued"] - v["done"],
            }
            for month, v in sorted(by_month.items())
        ]
        return pd.DataFrame(out)

    def authors_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
    ) -> pd.DataFrame:
        rows = self._rows(sheets, comments, filters)
        active = _active_flags(rows)
        agg: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "total": 0,
                "ours": 0,
                "waiting": 0,
                "chronic": 0,
                "closed_doc": 0,
                "cat_1": 0,
                "cat_2": 0,
                "cat_3": 0,
                "cat_4": 0,
                "cat_none": 0,
            }
        )
        for r in active:
            author = str(r.author or "").strip() or "Без автора"
            item = agg[author]
            item["total"] += 1
            if r.category_flag in OUR_FLAGS:
                item["ours"] += 1
            elif r.category_flag in WAITING_FLAGS:
                item["waiting"] += 1
            elif r.category_flag == "waiting_customer_chronic":
                item["chronic"] += 1
            elif r.category_flag == "closed_by_doc_status":
                item["closed_doc"] += 1
            cat = str(r.category or "").strip()
            if cat == CAT_1:
                item["cat_1"] += 1
            elif cat == CAT_2:
                item["cat_2"] += 1
            elif cat == CAT_3:
                item["cat_3"] += 1
            elif cat == CAT_4:
                item["cat_4"] += 1
            elif not cat:
                item["cat_none"] += 1
        out = []
        for author, v in agg.items():
            out.append(
                {
                    "Автор": author,
                    "Активных": v["total"],
                    "АТП ТЛП": v["ours"],
                    "Ждут заказчика": v["waiting"],
                    "Хроника": v["chronic"],
                    "Учтено A/B": v["closed_doc"],
                    "Принято": v["cat_1"],
                    "Формальное": v["cat_2"],
                    "Доп.треб.": v["cat_3"],
                    "Не принято": v["cat_4"],
                    "Без категории": v["cat_none"],
                    "% разбора": round(
                        (v["total"] - v["cat_none"]) / v["total"] * 100, 1
                    )
                    if v["total"]
                    else 0.0,
                }
            )
        out.sort(key=lambda x: (-x["Активных"], x["Автор"]))
        return pd.DataFrame(out)

    def lagging_frame(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
        limit: int = 50,
    ) -> pd.DataFrame:
        """Топ комплектов по просрочкам АТП ТЛП (активные замечания)."""
        rows = self._rows(sheets, comments, filters)
        active = _active_flags(rows)
        overdue_flags = {
            "new_overdue",
            "in_work_overdue",
            "rejected_overdue",
            "discussion_overdue",
        }
        by_complex: dict[str, int] = defaultdict(int)
        for r in active:
            if r.category_flag in overdue_flags:
                cx = str(r.complex or "").strip()
                if cx:
                    by_complex[cx] += 1
        if not by_complex:
            return pd.DataFrame()
        top = sorted(by_complex.items(), key=lambda x: (-x[1], x[0]))[:limit]

        totals: dict[str, dict[str, int]] = defaultdict(
            lambda: {"total": 0, "closed": 0}
        )
        doc_complex = {
            int(s["id"]): str(s.get("complex") or "").strip()
            for s in sheets
            if s.get("id") is not None
        }
        disc_by_complex: dict[str, str] = {}
        for s in sheets:
            cx = str(s.get("complex") or "").strip()
            if cx and str(s.get("discipline") or "").strip():
                disc_by_complex.setdefault(cx, str(s.get("discipline")).strip())
        for c in comments:
            cx = doc_complex.get(int(c.get("doc_id", -1)), "")
            if not cx:
                continue
            totals[cx]["total"] += 1
            if _is_closed(c.get("status")):
                totals[cx]["closed"] += 1
        out = []
        for cx, overdue in top:
            tot = totals.get(cx, {}).get("total", 0)
            cl = totals.get(cx, {}).get("closed", 0)
            out.append(
                {
                    "Комплект": cx,
                    "Дисциплина": disc_by_complex.get(cx, ""),
                    "Всего": tot,
                    "Закрыто": cl,
                    "Просрочек АТП ТЛП": overdue,
                    "% закрыто": round(cl / tot * 100, 1) if tot else 0.0,
                }
            )
        return pd.DataFrame(out)

    # ---------- Форматированный XLSX (xlsx_builder) ----------

    def build_formatted_xlsx(
        self,
        sheets: list[dict],
        comments: list[dict],
        kits: list[dict],
        *,
        output_dir: str | Path,
    ) -> list[Path]:
        """Форматированные XLSX по дисциплинам + сводка (`build_all_files`).

        Данные передаются во временный загрузчик `xlsx_builder` (без SQLite):
        `configure_data_source` возвращаем в исходное состояние после вызова.
        """
        import backend.src.domain.cde.vitro_core.xlsx_builder as xlsx_builder

        filtered_sheets = exclusions.filter_document_rows(sheets)
        prev = xlsx_builder._DATA_SOURCE["loader"]
        xlsx_builder.configure_data_source(
            lambda: {
                "documents": filtered_sheets,
                "comments": comments,
                "complexes": kits,
            }
        )
        try:
            return build_all_files(str(output_dir))
        finally:
            xlsx_builder.configure_data_source(prev)

    # ---------- Выборки → готовые файлы ----------

    def export_comments(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
        fmt: str,
        *,
        limit: int = 20000,
        subtitle: str = "",
    ) -> tuple[bytes, str, str]:
        df = self.comments_frame(sheets, comments, filters, limit=limit)
        if fmt == "xlsx":
            content = df_to_xlsx(df, "Замечания")
            name = export_filename("Замечания", "xlsx")
            return content, XLSX_MIME, name
        if fmt == "pdf":
            title = "Замечания"
            subtitle = subtitle or f"Выгрузка замечаний ({len(df)} строк)"
            content = build_pdf_bytes(
                title, df, subtitle=subtitle, max_rows=MAX_PDF_ROWS
            )
            name = export_filename("Замечания", "pdf")
            return content, PDF_MIME, name
        raise ExportError("Формат выгрузки: только xlsx или pdf")

    def export_summary(
        self,
        sheets: list[dict],
        comments: list[dict],
        kind: str,
        fmt: str,
        *,
        filters: CdeCommentFilters | None = None,
    ) -> tuple[bytes, str, str]:
        builders = {
            "discipline": (
                self.discipline_summary_frame,
                "Сводка по дисциплинам",
                "Сводка замечаний по дисциплинам проекта",
            ),
            "complex": (
                self.complex_summary_frame,
                "Сводка по комплектам",
                "Сводка замечаний по комплектам проекта",
            ),
        }
        if kind not in builders:
            raise ExportError(
                "Вид сводки: discipline или complex (для раздела — используйте "
                "выгрузку замечаний с фильтром)"
            )
        func, title, subtitle = builders[kind]
        df = func(sheets, comments, filters)
        if fmt == "xlsx":
            return df_to_xlsx(df, title), XLSX_MIME, export_filename(title, "xlsx")
        if fmt == "pdf":
            return (
                build_pdf_bytes(title, df, subtitle=subtitle),
                PDF_MIME,
                export_filename(title, "pdf"),
            )
        raise ExportError("Формат выгрузки: только xlsx или pdf")

    def export_analytics(
        self,
        sheets: list[dict],
        comments: list[dict],
        filters: CdeCommentFilters,
        kind: str,
        fmt: str,
    ) -> tuple[bytes, str, str]:
        if kind == "authors":
            df = self.authors_frame(sheets, comments, filters)
            title = "Аналитика авторов"
            subtitle = "Аналитика по авторам (активные замечания)"
        elif kind == "dynamics":
            df = self.dynamics_frame(sheets, comments, filters)
            title = "Динамика по месяцам"
            subtitle = "Динамика: выдача, выполнено АТП ТЛП, закрытие заказчиком"
        elif kind == "lagging":
            df = self.lagging_frame(sheets, comments, filters)
            title = "Топ просрочек АТП ТЛП"
            subtitle = "Комплекты с наибольшим числом просрочек АТП ТЛП"
        else:
            raise ExportError(
                "Вид аналитики: authors, dynamics или lagging"
            )
        if fmt == "xlsx":
            return df_to_xlsx(df, title), XLSX_MIME, export_filename(title, "xlsx")
        if fmt == "pdf":
            return (
                build_pdf_bytes(title, df, subtitle=subtitle),
                PDF_MIME,
                export_filename(title, "pdf"),
            )
        raise ExportError("Формат выгрузки: только xlsx или pdf")

    # ---------- Асинхронные точки входа сервиса ----------

    async def export_comments_async(
        self,
        repo,
        filters: CdeCommentFilters,
        fmt: str,
        *,
        limit: int = 20000,
        subtitle: str = "",
    ) -> tuple[bytes, str, str]:
        sheets, comments, _kits = await self._load(repo)
        return self.export_comments(
            sheets, comments, filters, fmt, limit=limit, subtitle=subtitle
        )

    async def export_summary_async(
        self,
        repo,
        kind: str,
        fmt: str,
        filters: CdeCommentFilters | None = None,
    ) -> tuple[bytes, str, str]:
        sheets, comments, _kits = await self._load(repo)
        return self.export_summary(
            sheets, comments, kind, fmt, filters=filters
        )

    async def export_analytics_async(
        self, repo, filters: CdeCommentFilters, kind: str, fmt: str
    ) -> tuple[bytes, str, str]:
        sheets, comments, _kits = await self._load(repo)
        return self.export_analytics(sheets, comments, filters, kind, fmt)
