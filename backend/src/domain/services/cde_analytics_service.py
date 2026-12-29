"""Аналитика CDE-tracker: сводка (5 секций), динамика, авторы, сроки.

Порт расчётов вкладок vitro-tracker (`summary.py`, `dynamics.py`,
`authors.py`, `deadlines.py`) на серверном `DataCatalogService` и
`CdeCatalogQueryService` (единые фильтры). Все цифры считаются один раз
на сервере из одного среза данных — страницы получают готовые числа.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from backend.src.domain.cde.entities import CdeCatalogRow
from backend.src.domain.cde.vitro_core.disciplines import GIS_DISCIPLINE
from backend.src.domain.cde.vitro_core.sheets import unique_vitro_sheets
from backend.src.domain.services.cde_catalog_service import DataCatalogService
from backend.src.domain.services.cde_query_service import (
    CATEGORIES,
    CdeCatalogQueryService,
    CdeCommentFilters,
    doc_status_group,
    extract_2nd_block,
    extract_4th_block,
)

_OUR_BUCKETS = ("≤10", "10–30", "30–90", ">90")
_OVERDUE_BUCKETS = ("10–30", "30–90", ">90")
_SHEET_GROUP_ORDER = (
    "A — утверждён",
    "B — к сдаче",
    "C — в работе",
    "И — информационный",
    "На согласовании Заказчика",
    "Готовится к загрузке",
    "Аннулировано",
    "Прочее",
)


def _norm(s: Any) -> str:
    return str(s or "").strip()


def _upper(s: Any) -> str:
    return _norm(s).upper()


def _in_range(day: str | None, date_from: str | None, date_to: str | None) -> bool:
    if not day:
        return False
    d = day[:10]
    if date_from and d < date_from[:10]:
        return False
    if date_to and d > date_to[:10]:
        return False
    return True


class CdeAnalyticsService:
    """Аналитические расчёты CDE-tracker (порт вкладок vitro-tracker)."""

    def __init__(
        self,
        catalog_service: DataCatalogService | None = None,
        query_service: CdeCatalogQueryService | None = None,
    ) -> None:
        self._catalog = catalog_service or DataCatalogService()
        self._query = query_service or CdeCatalogQueryService(self._catalog)

    # ---------- общие помощники ----------

    def _catalog_rows(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        filters: CdeCommentFilters | None,
        today: date | None = None,
    ) -> list[CdeCatalogRow]:
        rows = self._catalog.build_catalog(sheets, comments, today=today)
        if filters is not None:
            rows = self._query.filter_rows(rows, filters)
        return rows

    @staticmethod
    def _sheet_passes_filters(
        doc: dict[str, Any], f: CdeCommentFilters | None
    ) -> bool:
        if f is None:
            return True
        if f.disciplines:
            want = {
                GIS_DISCIPLINE if "ГИС" in d.strip().upper() else d.strip()
                for d in f.disciplines
            }
            disc = _norm(doc.get("discipline"))
            disc = GIS_DISCIPLINE if "ГИС" in disc.upper() else disc
            if disc not in want:
                return False
        if f.sections:
            if _norm(doc.get("section")) not in {_norm(x) for x in f.sections}:
                return False
        if f.complexes:
            if _upper(doc.get("complex")) not in {_upper(x) for x in f.complexes}:
                return False
        if f.locations:
            if extract_4th_block(doc.get("complex")) not in {
                _upper(x) for x in f.locations
            }:
                return False
        if f.marka:
            if extract_2nd_block(doc.get("complex")) != _upper(f.marka):
                return False
        if f.sheet_groups:
            if doc_status_group(doc.get("status")) not in {
                _norm(g) for g in f.sheet_groups
            }:
                return False
        return True

    @staticmethod
    def _comment_passes_status(
        c: dict[str, Any], f: CdeCommentFilters | None
    ) -> bool:
        if f is None:
            return True
        if f.remark_statuses and _norm(c.get("status")) not in {
            _norm(x) for x in f.remark_statuses
        }:
            return False
        if f.categories and _norm(c.get("category")) not in {
            _norm(x) for x in f.categories
        }:
            return False
        return True

    # ---------- 5.1 Сводка по проекту (5 секций) ----------

    def summary(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        filters: CdeCommentFilters | None = None,
        *,
        today: date | None = None,
    ) -> dict[str, Any]:
        sheet_by_id = {
            int(s["id"]): s for s in sheets if s.get("id") is not None
        }
        active = self._catalog_rows(sheets, comments, filters, today)

        # 1. Масштаб проекта — все замечания (с фильтрами по листам/статусам)
        scale = {"total_all": 0, "closed": 0, "completed": 0, "annulled": 0, "no_status": 0}
        for c in comments:
            doc = sheet_by_id.get(int(c.get("doc_id", -1)))
            if doc is None:
                continue
            if not self._sheet_passes_filters(doc, filters):
                continue
            if not self._comment_passes_status(c, filters):
                continue
            scale["total_all"] += 1
            st = _upper(c.get("status"))
            if st == "ЗАКРЫТО":
                scale["closed"] += 1
            elif st == "ВЫПОЛНЕНО":
                scale["completed"] += 1
            elif st == "АННУЛИРОВАНО":
                scale["annulled"] += 1
            elif not st:
                scale["no_status"] += 1

        # 2. Листы (уникальные, стандарт unique_vitro_sheets)
        filtered_sheets = [
            s for s in sheets if self._sheet_passes_filters(s, filters)
        ]
        uniq_sheets = unique_vitro_sheets(filtered_sheets)
        sheet_groups: dict[str, int] = {g: 0 for g in _SHEET_GROUP_ORDER}
        for s in uniq_sheets:
            grp = doc_status_group(s.get("status"))
            sheet_groups[grp] = sheet_groups.get(grp, 0) + 1
        sheets_section = {
            "total": len(uniq_sheets),
            "by_group": sheet_groups,
        }

        # 3. Замечания на стороне АТП ТЛП (holder == ours)
        ours_rows = [r for r in active if r.holder == "ours"]
        ours = {
            "total": len(ours_rows),
            "new": sum(1 for r in ours_rows if r.our_status == "new"),
            "in_work": sum(1 for r in ours_rows if r.our_status == "in_work"),
            "rejected": sum(1 for r in ours_rows if r.our_status == "rejected"),
            "discussion": sum(1 for r in ours_rows if r.our_status == "discussion"),
            "in_time": sum(1 for r in ours_rows if r.our_bucket == "≤10"),
            "overdue": sum(
                1 for r in ours_rows if r.our_bucket in _OVERDUE_BUCKETS
            ),
        }

        # 4. Замечания на стороне Заказчика
        customer_rows = [r for r in active if r.holder == "customer"]
        customer = {
            "total": len(customer_rows),
            "in_time": sum(
                1 for r in customer_rows if r.customer_bucket == "≤10"
            ),
            "overdue": sum(
                1 for r in customer_rows if r.customer_bucket in _OVERDUE_BUCKETS
            ),
            "by_bucket": {
                b: sum(1 for r in customer_rows if r.customer_bucket == b)
                for b in _OUR_BUCKETS
            },
            "customer_a": sum(1 for r in active if r.holder == "customer_a"),
            "annulled": sum(1 for r in active if r.holder == "annulled"),
        }

        # 5. Категории замечаний (оценка АТП ТЛП, ours)
        cat_counts = {cat: 0 for cat in CATEGORIES}
        none_count = 0
        for r in ours_rows:
            cat = _norm(r.category)
            if cat in cat_counts:
                cat_counts[cat] += 1
            elif not cat:
                none_count += 1
        categories = {
            "total": len(ours_rows),
            "by_category": cat_counts,
            "none": none_count,
        }

        return {
            "scale": scale,
            "sheets": sheets_section,
            "ours": ours,
            "customer": customer,
            "categories": categories,
        }

    # ---------- 5.2 Динамика по месяцам ----------

    def dynamics(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        filters: CdeCommentFilters | None = None,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        """Потоки замечаний по месяцам: поступление / ответ / закрытие."""
        sheet_by_id = {
            int(s["id"]): s for s in sheets if s.get("id") is not None
        }
        months: dict[str, dict[str, int]] = defaultdict(
            lambda: {"created": 0, "answers": 0, "closed": 0}
        )
        for c in comments:
            doc = sheet_by_id.get(int(c.get("doc_id", -1)))
            if doc is None:
                continue
            if not self._sheet_passes_filters(doc, filters):
                continue
            if not self._comment_passes_status(c, filters):
                continue

            created = _norm(c.get("created"))
            if created and _in_range(created, date_from, date_to):
                ym = created[:7]
                if len(ym) == 7:
                    months[ym]["created"] += 1

            fix = _norm(c.get("fix_date"))
            if fix and _in_range(fix, date_from, date_to):
                ym = fix[:7]
                if len(ym) == 7:
                    st = _upper(c.get("status"))
                    doc_status = _upper(doc.get("status"))
                    if st == "ВЫПОЛНЕНО" and doc_status not in (
                        "A",
                        "АННУЛИРОВАНО",
                    ):
                        months[ym]["answers"] += 1
                    elif st == "ЗАКРЫТО":
                        months[ym]["closed"] += 1

        return {
            "months": [
                {"month": ym, **months[ym]} for ym in sorted(months)
            ]
        }

    # ---------- 5.3 Авторы замечаний ----------

    def authors(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        filters: CdeCommentFilters | None = None,
        *,
        today: date | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        rows = self._catalog_rows(sheets, comments, filters, today)
        agg: dict[str, dict[str, int]] = defaultdict(
            lambda: {"total": 0, "ours": 0, "customer": 0}
        )
        for r in rows:
            author = _norm(r.author) or "Без автора"
            item = agg[author]
            item["total"] += 1
            if r.holder == "ours":
                item["ours"] += 1
            elif r.holder in ("customer", "customer_a"):
                item["customer"] += 1
        items = [
            {"author": author, **counts}
            for author, counts in agg.items()
        ]
        items.sort(key=lambda x: (-x["total"], x["author"]))
        return {
            "total_authors": len(items),
            "items": items[: max(1, limit)],
        }

    # ---------- 5.4 Сроки ответов и группы статусов листов ----------

    def deadlines(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        filters: CdeCommentFilters | None = None,
        *,
        today: date | None = None,
    ) -> dict[str, Any]:
        rows = self._catalog_rows(sheets, comments, filters, today)
        our_buckets = {b: 0 for b in _OUR_BUCKETS}
        customer_buckets = {b: 0 for b in _OUR_BUCKETS}
        for r in rows:
            if r.holder == "ours" and r.our_bucket in our_buckets:
                our_buckets[r.our_bucket] += 1
            elif r.holder == "customer" and r.customer_bucket in customer_buckets:
                customer_buckets[r.customer_bucket] += 1

        filtered_sheets = [
            s for s in sheets if self._sheet_passes_filters(s, filters)
        ]
        uniq = unique_vitro_sheets(filtered_sheets)
        groups: dict[str, int] = {g: 0 for g in _SHEET_GROUP_ORDER}
        for s in uniq:
            grp = doc_status_group(s.get("status"))
            groups[grp] = groups.get(grp, 0) + 1

        return {
            "sheet_groups": groups,
            "our_buckets": our_buckets,
            "customer_buckets": customer_buckets,
            "our_overdue": sum(our_buckets[b] for b in _OVERDUE_BUCKETS),
            "customer_overdue": sum(
                customer_buckets[b] for b in _OVERDUE_BUCKETS
            ),
        }
