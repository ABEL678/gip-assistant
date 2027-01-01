"""DataCatalogService — единый источник активных замечаний CDE-tracker.

Порт `_load_all_categorized_data` из vitro-tracker (vitro/ui/deadlines.py)
без Streamlit: расчёт `holder` (ours / customer / customer_a / annulled),
бакетов сроков (`our_bucket`, `customer_bucket`), `our_status` и
`category_flag`. Все страницы реестра/аналитики получают данные ТОЛЬКО
через этот сервис (единый источник цифр).

Исправление известной проблемы (задача 2.4): `history_summary` / `_is_closed`
смешивали «Закрыто» (закрыто заказчиком) и «Выполнено» (переведено АТП ТЛП);
здесь они считаются РАЗДЕЛЬНО (`closed` vs `completed`) во всех сервисах
и билдерах. Единый классификатор — `classify_comment_status`.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from backend.src.domain.cde.entities import CdeCatalogRow
from backend.src.domain.cde.vitro_core import exclusions, workdays

SLA_DAYS = 10
ABANDONED_DAYS = 90
CHRONIC_WORKDAYS = 90

# Активные для реестра замечаний статусы (как в vitro-tracker).
CATALOG_STATUSES = (
    "Новое",
    "Принято в работу",
    "Не принято",
    "К обсуждению",
    "Выполнено",
)

# Статусы замечаний: раздельные группы (фикс _is_closed).
STATUS_CLOSED = {"ЗАКРЫТО"}
STATUS_COMPLETED = {"ВЫПОЛНЕНО"}
STATUS_ANNULLED = {"АННУЛИРОВАНО"}
STATUS_ACTIVE = {
    "НОВОЕ",
    "ПРИНЯТО В РАБОТУ",
    "НЕ ПРИНЯТО",
    "К ОБСУЖДЕНИЮ",
}


def classify_comment_status(title: str | None) -> str:
    """Класс статуса замечания: closed / completed / annulled / active / other.

    «Закрыто» и «Выполнено» — РАЗНЫЕ классы (задача 2.4): нельзя смешивать.
    """
    s = (title or "").strip().upper()
    if s in STATUS_CLOSED:
        return "closed"
    if s in STATUS_COMPLETED:
        return "completed"
    if s in STATUS_ANNULLED:
        return "annulled"
    if s in STATUS_ACTIVE:
        return "active"
    return "other"


class DataCatalogService:
    """Единый сервис данных CDE-tracker (порт `_load_all_categorized`)."""

    def build_catalog(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
        *,
        today: date | None = None,
    ) -> list[CdeCatalogRow]:
        """Активные замечания с расчётом holder / бакетов / category_flag.

        sheets — строки листов (dict с ключами documents vitro-tracker),
        comments — замечания (dict). Возвращает список CdeCatalogRow.
        Исключённые листы (правило суффикса ЗД) отсеиваются единым фильтром.
        """
        today = today or date.today()
        sheet_by_id = {int(s["id"]): s for s in sheets if s.get("id") is not None}

        result: list[CdeCatalogRow] = []
        for c in comments:
            if c.get("status") not in CATALOG_STATUSES:
                continue
            if not c.get("created"):
                continue
            doc = sheet_by_id.get(int(c.get("doc_id")))
            if doc is None:
                continue

            created = workdays.parse_date(c.get("created") or "")
            if not created:
                continue
            fix_str = c.get("fix_date") or None
            fix_d = workdays.parse_date(fix_str) if fix_str else None
            cat_str = c.get("category_date") or None
            cat_d = workdays.parse_date(cat_str) if cat_str else None

            status = c.get("status")
            doc_status = (doc.get("status") or "").strip().upper()

            due = workdays.add_workdays(created, SLA_DAYS)
            cust_due = workdays.add_workdays(fix_d, SLA_DAYS) if fix_d else None
            movements = [d for d in (created, fix_d, cat_d) if d]
            last_movement = max(movements) if movements else created
            days_since_movement = (today - last_movement).days
            wd_overdue_work = workdays.workdays_between(due, today) if today > due else 0
            wd_waiting_customer = 0
            if cust_due and today > cust_due:
                wd_waiting_customer = workdays.workdays_between(cust_due, today)

            holder = "other"
            if doc_status == "АННУЛИРОВАНО":
                holder = "annulled"
            elif doc_status == "A":
                holder = "customer_a"
            elif status == "Выполнено":
                holder = "customer"
            elif status in ("Новое", "Принято в работу", "Не принято", "К обсуждению"):
                holder = "ours"

            our_status = None
            if holder == "ours":
                our_status = {
                    "Новое": "new",
                    "Принято в работу": "in_work",
                    "Не принято": "rejected",
                    "К обсуждению": "discussion",
                }.get(status)

            our_bucket = None
            if holder == "ours":
                if wd_overdue_work == 0:
                    our_bucket = "≤10"
                elif wd_overdue_work <= 20:
                    our_bucket = "10–30"
                elif wd_overdue_work <= 80:
                    our_bucket = "30–90"
                else:
                    our_bucket = ">90"

            customer_bucket = None
            if holder == "customer":
                if cust_due is None or wd_waiting_customer == 0:
                    customer_bucket = "≤10"
                elif wd_waiting_customer <= 30:
                    customer_bucket = "10–30"
                elif wd_waiting_customer <= 90:
                    customer_bucket = "30–90"
                else:
                    customer_bucket = ">90"

            category = "other"
            if status == "Выполнено":
                if doc_status in ("A", "B"):
                    category = "closed_by_doc_status"
                elif cust_due and wd_waiting_customer > CHRONIC_WORKDAYS:
                    category = "waiting_customer_chronic"
                elif cust_due and wd_waiting_customer > 30:
                    category = "waiting_customer_overdue"
                elif cust_due and today > cust_due:
                    category = "waiting_customer"
                else:
                    category = "waiting_customer_ontime"
            elif status == "Не принято":
                if fix_d:
                    reject_due = workdays.add_workdays(fix_d, SLA_DAYS)
                    if today > reject_due:
                        category = (
                            "abandoned"
                            if days_since_movement > ABANDONED_DAYS
                            else "rejected_overdue"
                        )
                    else:
                        category = "rejected_in_progress"
                else:
                    category = (
                        "rejected_overdue" if today > due else "rejected_in_progress"
                    )
            elif status == "Новое":
                if today > due:
                    category = (
                        "abandoned"
                        if days_since_movement > ABANDONED_DAYS
                        else "new_overdue"
                    )
                else:
                    category = "new_in_progress"
            elif status == "Принято в работу":
                if today > due:
                    category = (
                        "abandoned"
                        if days_since_movement > ABANDONED_DAYS
                        else "in_work_overdue"
                    )
                else:
                    category = "in_work_in_progress"
            elif status == "К обсуждению":
                if today > due:
                    category = (
                        "abandoned"
                        if days_since_movement > ABANDONED_DAYS
                        else "discussion_overdue"
                    )
                else:
                    category = "discussion_in_progress"

            row = CdeCatalogRow(
                id=int(c["id"]),
                doc_id=int(c["doc_id"]),
                comment=c.get("comment"),
                status=status,
                doc_status=doc_status,
                author=c.get("author"),
                discipline=doc.get("discipline"),
                section=doc.get("section"),
                complex=doc.get("complex"),
                sheet=clean_leaf(doc.get("leaf")),
                sheet_raw=doc.get("leaf"),
                sheet_number=doc.get("sheet_number"),
                sheet_name=doc.get("name"),
                created=c.get("created"),
                fix_date=fix_str,
                category=c.get("category"),
                category_date=cat_str,
                category_user=c.get("category_user"),
                category_version=int(c.get("category_version") or 0),
                due_date=due.isoformat(),
                customer_due_date=cust_due.isoformat() if cust_due else None,
                days_overdue_work=wd_overdue_work,
                days_waiting_customer=wd_waiting_customer,
                wd_since_created=workdays.workdays_between(created, today),
                days_since_movement=days_since_movement,
                holder=holder,
                our_status=our_status,
                our_bucket=our_bucket,
                customer_bucket=customer_bucket,
                category_flag=category,
                vitro_guid=doc.get("vitro_guid"),
                vitro_version=doc.get("vitro_version"),
            )
            result.append(row)

        # Единая точка исключения листов (правило «суффикс ЗД»).
        rows = [r for r in result if exclusions.keep_sheet(r.complex, r.sheet_number)]
        return rows

    def build_history_summary(
        self,
        sheets: list[dict[str, Any]],
        comments: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Сводка по комплектам с РАЗДЕЛЬНЫМИ «Закрыто» и «Выполнено» (задача 2.4).

        В vitro-tracker `history_summary` считала оба статуса как `closed`;
        здесь колонки раздельные: closed — только «Закрыто», completed —
        только «Выполнено». `total`, `annulled`, `active`, `percent`
        сохраняют прежний смысл; percent = (closed + completed + annulled)
        / total * 100.
        """
        doc_by_id = {int(d["id"]): d for d in sheets if d.get("id") is not None}
        agg: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "total": 0,
                "closed": 0,
                "completed": 0,
                "annulled": 0,
                "active": 0,
                "other": 0,
                "discipline": "",
                "section": "",
            }
        )
        for c in comments:
            doc = doc_by_id.get(int(c.get("doc_id")))
            if doc is None:
                continue
            comp = doc.get("complex")
            if not comp:
                continue
            row = agg[comp]
            row["total"] += 1
            row["discipline"] = row["discipline"] or doc.get("discipline")
            row["section"] = row["section"] or doc.get("section")
            kind = classify_comment_status(c.get("status"))
            row[kind] = row.get(kind, 0) + 1

        out: list[dict[str, Any]] = []
        for comp, row in agg.items():
            total = row["total"]
            pct = (
                0.0
                if total == 0
                else round((row["closed"] + row["completed"] + row["annulled"]) / total * 100, 1)
            )
            out.append(
                {
                    "complex": comp,
                    "discipline": row["discipline"],
                    "section": row["section"],
                    "total": total,
                    "closed": row["closed"],
                    "completed": row["completed"],
                    "annulled": row["annulled"],
                    "active": row["active"],
                    "percent": pct,
                }
            )
        out.sort(key=lambda r: r["complex"])
        return out


def clean_leaf(leaf: Any) -> str:
    """Нормализованный ключ листа (порт clean_leaf_key)."""
    from backend.src.domain.cde.vitro_core.text_utils import clean_leaf_key

    return clean_leaf_key(leaf)
