"""Сервис запросов реестра CDE-tracker: фильтры, пагинация, поиск, справочники.

Порт фильтрации vitro-tracker (`_filters.py`: каскад Дисциплина → Раздел →
Расположение → Комплект → Марка, статусы замечания/листа, поиск с
нормализацией гомоглифов) поверх единого сервиса данных `DataCatalogService`.
Все расчёты — на сервере; страница получает только страницу выборки.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.src.domain.cde.entities import CdeCatalogRow
from backend.src.domain.cde.vitro_core.disciplines import GIS_DISCIPLINE, discipline_name
from backend.src.domain.cde.vitro_core.text_utils import clean_leaf_key, normalize_homoglyphs
from backend.src.domain.services.cde_catalog_service import DataCatalogService

CAT_1 = "Принято/корректное"
CAT_2 = "Формальное/нет влияния на СМР"
CAT_3 = "Доп.требование/отсутствует в ТЗ"
CAT_4 = "Не принято/нарушение ТНПА"
CATEGORIES: tuple[str, ...] = (CAT_1, CAT_2, CAT_3, CAT_4)

SHEET_GROUPS: tuple[str, ...] = (
    "A — утверждён",
    "B — к сдаче",
    "C — в работе",
    "И — информационный",
    "На согласовании Заказчика",
    "Готовится к загрузке",
    "Аннулировано",
    "Прочее",
)

SORT_FIELDS = frozenset(
    {"id", "created", "status", "author", "complex", "category", "sheet_number"}
)


def doc_status_group(raw: str | None) -> str:
    """Сырой статус листа → группа (порт `_doc_status_group` vitro)."""
    if raw is None:
        return "Прочее"
    s = str(raw).strip().upper()
    if s == "A":
        return "A — утверждён"
    if s == "B":
        return "B — к сдаче"
    if s == "C":
        return "C — в работе"
    if s == "И":
        return "И — информационный"
    if s in ("ДЛЯ СОГЛАСОВАНИЯ", "НА РАССМОТРЕНИИ"):
        return "На согласовании Заказчика"
    if s in ("НА КОРРЕКТИРОВКЕ", "РАЗМЕЩЕНО"):
        return "Готовится к загрузке"
    if s == "АННУЛИРОВАНО":
        return "Аннулировано"
    return "Прочее"


def extract_2nd_block(complex_code: str | None) -> str:
    """Марка комплекта — 2-й блок шифра (АТ-РД-КЖ1-1-00 → КЖ1)."""
    if not complex_code:
        return ""
    parts = str(complex_code).split("-")
    return parts[2].strip().upper() if len(parts) >= 3 else ""


def extract_4th_block(complex_code: str | None) -> str:
    """Расположение — 4-й блок шифра (АТ-РД-КЖ1-1-00 → 00)."""
    if not complex_code:
        return ""
    parts = str(complex_code).split("-")
    return parts[3].strip().upper() if len(parts) >= 4 else ""


@dataclass(slots=True)
class CdeCommentFilters:
    """Фильтры реестра замечаний (порт стандартного фильтр-бара)."""

    disciplines: tuple[str, ...] = ()
    sections: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    complexes: tuple[str, ...] = ()
    marka: str = ""
    remark_statuses: tuple[str, ...] = ()
    sheet_groups: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    q: str = ""


class CdeCatalogQueryService:
    """Запросы страниц CDE-tracker над единым `DataCatalogService`."""

    def __init__(self, catalog_service: DataCatalogService | None = None) -> None:
        self._catalog = catalog_service or DataCatalogService()

    # ---------- Реестр ----------

    async def list_comments(
        self,
        repo,
        filters: CdeCommentFilters,
        *,
        page: int = 1,
        page_size: int = 50,
        sort: str = "id",
        order: str = "asc",
    ) -> dict[str, Any]:
        """Страница отфильтрованного реестра замечаний (серверная пагинация)."""
        sheets = await repo.load_sheets()
        comments = await repo.load_comments()
        rows = self._catalog.build_catalog(
            [s.as_dict() for s in sheets],
            [c.as_dict() for c in comments],
        )
        filtered = self.filter_rows(rows, filters)
        sorted_rows = self._sort_rows(filtered, sort, order)
        total = len(sorted_rows)
        page = max(1, page)
        page_size = max(1, min(200, page_size))
        start = (page - 1) * page_size
        chunk = sorted_rows[start : start + page_size]
        return {
            "items": [self._row_to_dict(r) for r in chunk],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def filter_rows(
        self, rows: list[CdeCatalogRow], f: CdeCommentFilters
    ) -> list[CdeCatalogRow]:
        """Применить каскадные фильтры (порт `apply_df_filters`)."""
        out = rows
        if f.disciplines:
            want = {d.strip() for d in f.disciplines}
            # ГИС схлопываем в одну дисциплину, как в vitro-фильтрах
            want = {GIS_DISCIPLINE if "ГИС" in w.upper() else w for w in want}
            out = [
                r
                for r in out
                if (GIS_DISCIPLINE if "ГИС" in (r.discipline or "").upper() else (r.discipline or "").strip())
                in want
            ]
        if f.sections:
            want_s = {s.strip() for s in f.sections}
            out = [r for r in out if (r.section or "").strip() in want_s]
        if f.complexes:
            want_c = {c.strip().upper() for c in f.complexes}
            out = [r for r in out if (r.complex or "").strip().upper() in want_c]
        if f.locations:
            want_l = {x.strip().upper() for x in f.locations}
            out = [r for r in out if extract_4th_block(r.complex) in want_l]
        if f.marka:
            m = f.marka.strip().upper()
            out = [r for r in out if extract_2nd_block(r.complex) == m]
        if f.remark_statuses:
            want_st = {s.strip() for s in f.remark_statuses}
            out = [r for r in out if (r.status or "").strip() in want_st]
        if f.sheet_groups:
            want_g = {g.strip() for g in f.sheet_groups}
            out = [r for r in out if doc_status_group(r.doc_status) in want_g]
        if f.categories:
            want_cat = {c.strip() for c in f.categories}
            out = [r for r in out if (r.category or "").strip() in want_cat]
        if f.q and f.q.strip():
            needle = normalize_homoglyphs(f.q.strip().lower())
            out = [r for r in out if self._matches(r, needle)]
        return out

    @staticmethod
    def _matches(row: CdeCatalogRow, needle: str) -> bool:
        fields = [
            row.comment,
            row.sheet_number,
            row.sheet_name,
            row.sheet_raw,
            row.sheet,
            row.complex,
            row.author,
        ]
        for value in fields:
            if not value:
                continue
            norm = normalize_homoglyphs(str(value).lower())
            if needle in norm:
                return True
        # Поиск по clean_leaf_key (имя файла без .pdf и с нормализацией)
        if row.sheet_raw and needle in clean_leaf_key(row.sheet_raw).lower():
            return True
        return False

    @staticmethod
    def _sort_rows(
        rows: list[CdeCatalogRow], sort: str, order: str
    ) -> list[CdeCatalogRow]:
        key_name = sort if sort in SORT_FIELDS else "id"
        reverse = (order or "asc").lower() == "desc"

        def _key(r: CdeCatalogRow):
            val = getattr(r, key_name, None)
            if val is None:
                return ""
            return str(val)

        return sorted(rows, key=_key, reverse=reverse)

    @staticmethod
    def _row_to_dict(r: CdeCatalogRow) -> dict[str, Any]:
        return {
            "id": r.id,
            "doc_id": r.doc_id,
            "comment": r.comment,
            "status": r.status,
            "doc_status": r.doc_status,
            "sheet_group": doc_status_group(r.doc_status),
            "author": r.author,
            "discipline": r.discipline,
            "section": r.section,
            "complex": r.complex,
            "location": extract_4th_block(r.complex),
            "marka": extract_2nd_block(r.complex),
            "sheet": r.sheet,
            "sheet_raw": r.sheet_raw,
            "sheet_number": r.sheet_number,
            "sheet_name": r.sheet_name,
            "created": r.created,
            "fix_date": r.fix_date,
            "category": r.category,
            "category_date": r.category_date,
            "category_user": r.category_user,
            "category_version": r.category_version,
            "holder": r.holder,
            "our_status": r.our_status,
            "our_bucket": r.our_bucket,
            "customer_bucket": r.customer_bucket,
            "category_flag": r.category_flag,
            "due_date": r.due_date,
            "days_overdue_work": r.days_overdue_work,
            "days_waiting_customer": r.days_waiting_customer,
            "vitro_guid": r.vitro_guid,
            "vitro_version": r.vitro_version,
        }

    # ---------- Справочники FilterBar ----------

    async def filter_options(self, repo) -> dict[str, Any]:
        """Справочники каскада и статусов для FilterBar (с сервера)."""
        sheets = await repo.load_sheets()
        comments = await repo.load_comments()
        sheet_dicts = [s.as_dict() for s in sheets]
        comment_dicts = [c.as_dict() for c in comments]
        rows = self._catalog.build_catalog(sheet_dicts, comment_dicts)

        disciplines: dict[str, str] = {}
        for s in sheet_dicts:
            raw = str(s.get("discipline") or "").strip()
            if not raw:
                continue
            code = GIS_DISCIPLINE if "ГИС" in raw.upper() else raw
            disciplines.setdefault(
                code,
                code if code == GIS_DISCIPLINE else f"{code} — {discipline_name(code)}",
            )

        sections = sorted(
            {str(s.get("section")).strip() for s in sheet_dicts if str(s.get("section") or "").strip()}
        )
        complexes = sorted(
            {str(s.get("complex")).strip() for s in sheet_dicts if str(s.get("complex") or "").strip()}
        )
        marks = sorted({extract_2nd_block(c) for c in complexes if extract_2nd_block(c)})
        locations = sorted(
            {extract_4th_block(c) for c in complexes if extract_4th_block(c)}
        )
        remark_statuses = sorted({(r.status or "") for r in rows if r.status})
        # известные статусы замечаний из данных + справочник групп листов
        return {
            "disciplines": [
                {"code": code, "label": label} for code, label in sorted(disciplines.items())
            ],
            "sections": sections,
            "complexes": complexes,
            "locations": locations,
            "marks": marks,
            "remark_statuses": remark_statuses,
            "sheet_groups": list(SHEET_GROUPS),
            "categories": list(CATEGORIES),
        }
