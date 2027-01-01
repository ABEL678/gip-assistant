"""Сервис «План выдачи комплектов» (этап 7, change cde-tracker).

Объединяет порт `vitro/ui/plan.py` (`vitro_core.plan_core`) с данными
проекта из репозитория: загрузка ведомостей Excel, общая таблица
комплектов со статусами, бублики (числа), детальный план по листам,
выгрузка периода и «Обновить статусы» во внешнем Excel.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from backend.src.domain.cde.vitro_core import sheets as sheets_core
from backend.src.domain.cde.vitro_core.kit_status_export import (
    KIT_STATUS_COL,
    _apply_kit_statuses_resolved,
    _find_kit_code_sheet,
    extract_filename,
    xlsx_add_kit_status,
)
from backend.src.domain.cde.vitro_core.plan_core import (
    KIT_STATUS_OPTIONS,
    MAX_DETAIL_ROWS,
    _apply_overview_filters,
    _apply_period_to_overview,
    _extract_2nd_block,
    _extract_4th_block,
    build_import_log_rows,
    build_overview,
    build_sheet_plan_table,
    norm_kit_rows,
    overview_display_rows,
    period_label,
    plan_totals,
)
from backend.src.domain.cde.vitro_core.plan_xlsx import (
    _kit_code_of,
    build_drawings_template,
    build_kits_template,
    build_plan_export,
    parse_drawings_workbook,
    parse_kits_workbook,
)


class PlanUploadError(ValueError):
    """Файл ведомости отклонён (невалидный / нет колонки шифра)."""


@dataclass(slots=True)
class CdePlanFilters:
    """Фильтры плана выдачи (стандартный фильтр-бар + статус комплекта)."""

    disciplines: tuple[str, ...] = ()
    sections: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    complexes: tuple[str, ...] = ()
    marka: str = ""
    kit_statuses: tuple[str, ...] = ()
    only_dated: bool = False


def _flt(filters: CdePlanFilters | None) -> dict[str, Any]:
    f = filters or CdePlanFilters()
    return {
        "disc": tuple(f.disciplines or ()),
        "section": tuple(f.sections or ()),
        "kits": tuple(f.complexes or ()),
        "block_codes": tuple(f.locations or ()),
        "marka": f.marka or "",
        "extra": {
            "kit_status": tuple(f.kit_statuses or ()),
            "only_dated": bool(f.only_dated),
        },
    }


def _iso(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()[:10]
    s = str(value).strip()
    return s or None


def _parse_iso_date(value: str | None) -> date | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError as err:
        raise ValueError(f"Некорректная дата периода: {s}") from err


def kit_status_maps(sheet_rows) -> tuple[dict, dict]:
    """(статусы, ревизии) комплексов из среза листов проекта."""
    rows = [
        r.as_dict() if hasattr(r, "as_dict") else dict(r) for r in (sheet_rows or [])
    ]
    grouped_valid = sheets_core._group_sheets_by_complex(rows)
    statuses = {
        cx: sheets_core._kit_status_from_rows(rs)
        for cx, rs in grouped_valid.items()
    }
    grouped_all = sheets_core._group_sheets_by_complex(
        rows, include_invalid=True
    )
    metrics: dict[str, dict] = {}
    for cx, rs in grouped_all.items():
        rev, dt = sheets_core._kit_revision_from_rows(rs)
        metrics[cx] = {"revision": rev, "date": dt}
    return statuses, metrics


class CdePlanService:
    """Логика страницы «План выдачи комплектов»."""

    # ---------- Шаблоны ----------

    def template_bytes(self, kind: str) -> tuple[bytes, str]:
        if kind == "kits":
            return (
                build_kits_template(),
                "Шаблон_Ведомость_основных_комплектов.xlsx",
            )
        if kind == "drawings":
            return (
                build_drawings_template(),
                "Шаблон_Ведомость_чертежей.xlsx",
            )
        raise ValueError("Неизвестный шаблон: нужен kits или drawings")

    # ---------- Загрузка ведомостей (7.1) ----------

    async def upload_kits(
        self,
        repo,
        files: list[tuple[str, bytes]],
        *,
        replace: bool,
        user: str,
    ) -> dict[str, Any]:
        rows: list[dict] = []
        warnings: list[str] = []
        for filename, data in files:
            r, w = parse_kits_workbook(data, filename)
            rows += r
            warnings += w
        if not rows:
            detail = "; ".join(warnings[:3]) or "строки комплектов не распознаны"
            raise PlanUploadError(
                "Ведомость отклонена: не найдена колонка шифра или "
                f"наименования комплекта — {detail}"
            )
        norm_rows, norm_warns = norm_kit_rows(rows)
        warnings += norm_warns
        if not norm_rows:
            raise PlanUploadError(
                "Ведомость отклонена: не найдена колонка шифра — ни одна "
                "строка не похожа на шифр комплекта"
            )
        removed = 0
        if replace:
            keep = {r["code"] for r in norm_rows}
            existing = await repo.load_plan_kits()
            stale = [
                k["code"]
                for k in existing
                if k["code"] not in keep
                or not sheets_core.is_valid_kit_code(k["code"])
            ]
            if stale:
                removed = await repo.delete_plan_kits(stale)
        saved = await repo.upsert_plan_kits(norm_rows, user)
        files_str = ", ".join(name for name, _ in files)
        await repo.log_plan_upload(
            {
                "uploaded_by": user,
                "filename": files_str,
                "kind": "kits",
                "rows": saved,
                "status": "WARN" if warnings else "OK",
                "message": f"Ведомость комплектов: {saved} строк; "
                f"файлы: {files_str}",
            }
        )
        return {
            "saved": saved,
            "removed": removed,
            "warnings": warnings,
            "kits": len(norm_rows),
        }

    async def upload_drawings(
        self,
        repo,
        files: list[tuple[str, bytes]],
        *,
        default_kit: str = "",
        user: str,
    ) -> dict[str, Any]:
        default_codes: list[str] = []
        for chunk in (default_kit or "").split(","):
            code = _kit_code_of(chunk)
            if code:
                default_codes.append(code)
        drawings_rows: list[dict] = []
        warnings: list[str] = []
        drawings_kits: dict[str, str] = {}
        for idx, (filename, data) in enumerate(files):
            dk = (
                default_codes[idx]
                if idx < len(default_codes)
                else (default_codes[0] if len(default_codes) == 1 else "")
            )
            r, w, k = parse_drawings_workbook(data, filename, dk)
            drawings_rows += r
            warnings += w
            for code, kname in k.items():
                if kname and not drawings_kits.get(code):
                    drawings_kits[code] = kname
                drawings_kits.setdefault(code, drawings_kits.get(code, ""))
        if not drawings_rows:
            detail = "; ".join(warnings[:3]) or "строки чертежей не распознаны"
            raise PlanUploadError(
                "Ведомость отклонена: не найдена колонка шифра или "
                f"наименования чертежа — {detail}"
            )
        existing = await repo.load_plan_kits()
        existing_codes = {k["code"] for k in existing}
        # Патч 21.1: новые комплекты из ведомости чертежей не создаются
        filtered_kits = {
            c: n for c, n in drawings_kits.items() if c in existing_codes
        }
        drawings_rows = [
            r for r in drawings_rows if r["kit_code"] in existing_codes
        ]
        skipped = len(drawings_kits) - len(filtered_kits)
        if drawings_rows:
            stub_rows, stub_warns = norm_kit_rows(
                [{"code": c, "name": n} for c, n in filtered_kits.items()]
            )
            warnings += stub_warns
            if stub_rows:
                await repo.upsert_plan_kits(stub_rows, user)
        saved = await repo.replace_plan_drawings_for_kits(drawings_rows, user)
        files_str = ", ".join(name for name, _ in files)
        await repo.log_plan_upload(
            {
                "uploaded_by": user,
                "filename": files_str,
                "kind": "drawings",
                "rows": saved,
                "status": "WARN" if warnings else "OK",
                "message": f"Ведомости чертежей: {saved} листов; "
                f"файлы: {files_str}",
            }
        )
        return {
            "saved": saved,
            "kits": len({r["kit_code"] for r in drawings_rows}),
            "skipped_new_kits": skipped,
            "warnings": warnings,
        }

    async def clear_plan(self, repo, *, user: str) -> None:
        await repo.clear_plan()
        await repo.log_plan_upload(
            {
                "uploaded_by": user,
                "filename": None,
                "kind": "plan_clear",
                "rows": 0,
                "status": "OK",
                "message": f"План выдачи очищен. Пользователь: {user}",
            }
        )

    # ---------- Чтение плана ----------

    async def _load_frames(self, repo):
        plan_kits = await repo.load_plan_kits()
        drawings = await repo.load_plan_drawings()
        sheets = await repo.load_sheets()
        kits = await repo.load_kits()
        plan_df = pd.DataFrame(plan_kits) if plan_kits else pd.DataFrame(
            columns=[
                "code", "name", "discipline", "section", "plan_status",
                "due_date", "due_comment", "updated_at", "updated_by",
            ]
        )
        drawings_df = (
            pd.DataFrame(drawings)
            if drawings
            else pd.DataFrame(
                columns=[
                    "id", "kit_code", "sheet_no", "title", "discipline",
                    "section", "qty", "planned_date", "source", "source_file",
                ]
            )
        )
        sheet_rows = [s.as_dict() for s in sheets]
        kit_rows = [k.as_dict() for k in kits]
        return plan_df, drawings_df, sheet_rows, kit_rows

    @staticmethod
    def _overview_frame(plan_df, drawings_df, sheet_rows, kit_rows):
        from backend.src.domain.cde.vitro_core import exclusions

        if not drawings_df.empty:
            drawings_df = exclusions.filter_plan_df(drawings_df)
        overview = build_overview(
            plan_df, drawings_df, sheet_rows, kit_rows, include_vitro_only=True
        )
        return overview, drawings_df

    async def overview(
        self,
        repo,
        filters: CdePlanFilters | None = None,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        plan_df, drawings_df, sheet_rows, kit_rows = await self._load_frames(repo)
        overview, _drawings = self._overview_frame(
            plan_df, drawings_df, sheet_rows, kit_rows
        )
        flt = _flt(filters)
        filtered = _apply_overview_filters(overview, flt)
        totals = plan_totals(filtered)
        d_from = _parse_iso_date(date_from)
        d_to = _parse_iso_date(date_to)
        shown = _apply_period_to_overview(filtered, d_from, d_to)
        rows = overview_display_rows(shown)
        for r in rows:
            r["due_date"] = _iso(r.get("due_date"))
        return {
            "items": rows,
            "totals": totals,
            "period_label": period_label(d_from, d_to),
            "filter_options": self._filter_options(overview),
            "kit_status_options": list(KIT_STATUS_OPTIONS),
            "has_plan_data": bool(not overview.empty),
        }

    @staticmethod
    def _filter_options(overview) -> dict[str, Any]:
        if overview is None or overview.empty:
            return {
                "disciplines": [],
                "sections": [],
                "locations": [],
                "complexes": [],
                "markas": [],
            }
        codes = sorted({str(c) for c in overview["code"].tolist()})
        names = {}
        if "name" in overview.columns:
            for _, r in overview.iterrows():
                names[str(r["code"])] = r.get("name") or ""
        return {
            "disciplines": sorted(
                {str(d) for d in overview["discipline"].dropna().tolist() if d}
            ),
            "sections": sorted(
                {str(s) for s in overview["section"].dropna().tolist() if s}
            ),
            "locations": sorted(
                {
                    _extract_4th_block(c)
                    for c in codes
                    if _extract_4th_block(c)
                }
            ),
            "complexes": [
                {"code": c, "name": names.get(c, "")} for c in codes
            ],
            "markas": sorted(
                {_extract_2nd_block(c) for c in codes if _extract_2nd_block(c)}
            ),
        }

    async def sheet_plan(
        self,
        repo,
        filters: CdePlanFilters | None = None,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        plan_df, drawings_df, sheet_rows, kit_rows = await self._load_frames(repo)
        overview, drawings = self._overview_frame(
            plan_df, drawings_df, sheet_rows, kit_rows
        )
        flt = _flt(filters)
        filtered = _apply_overview_filters(overview, flt)
        d_from = _parse_iso_date(date_from)
        d_to = _parse_iso_date(date_to)
        table = build_sheet_plan_table(
            filtered, drawings, sheet_rows, plan_df, flt, d_from, d_to
        )
        total = len(table)
        shown = table.head(MAX_DETAIL_ROWS)
        items = []
        for _, r in shown.iterrows():
            item = {}
            for col in table.columns:
                val = r[col]
                if col in ("Плановая дата", "Фактическая дата"):
                    item[col] = _iso(val)
                elif pd.isna(val):
                    item[col] = ""
                else:
                    item[col] = val
            items.append(item)
        return {
            "items": items,
            "total": total,
            "shown": int(len(items)),
            "period_label": period_label(d_from, d_to),
        }

    async def export_sheets(
        self,
        repo,
        filters: CdePlanFilters | None = None,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> tuple[bytes, str]:
        plan_df, drawings_df, sheet_rows, kit_rows = await self._load_frames(repo)
        overview, drawings = self._overview_frame(
            plan_df, drawings_df, sheet_rows, kit_rows
        )
        flt = _flt(filters)
        filtered = _apply_overview_filters(overview, flt)
        d_from = _parse_iso_date(date_from)
        d_to = _parse_iso_date(date_to)
        table = build_sheet_plan_table(
            filtered, drawings, sheet_rows, plan_df, flt, d_from, d_to
        )
        content = build_plan_export(table, period_label=period_label(d_from, d_to))
        name = f"План выдачи, листы {period_label(d_from, d_to)}.xlsx"
        return content, name.replace(" — ", "-").replace(" ", "_")

    # ---------- Сроки готовности ----------

    async def update_due_dates(
        self, repo, changes: dict[str, str | None], *, user: str
    ) -> dict[str, Any]:
        cleaned: dict[str, str | None] = {}
        for code, value in (changes or {}).items():
            key = str(code or "").strip()
            if not key:
                continue
            if value is None or str(value).strip() == "":
                cleaned[key] = None
                continue
            iso = str(value).strip()[:10]
            try:
                date.fromisoformat(iso)
            except ValueError as err:
                raise ValueError(f"Некорректная дата срока: {value}") from err
            cleaned[key] = iso
        if not cleaned:
            return {"updated": 0}
        n = await repo.update_plan_due_dates(cleaned, user)
        return {"updated": n}

    # ---------- Журнал загрузок ----------

    async def upload_log(self, repo, limit: int = 30) -> dict[str, Any]:
        rows = await repo.list_plan_upload_log(limit=limit)
        events = []
        for r in rows:
            item = dict(r)
            ts = item.get("uploaded_at")
            if hasattr(ts, "isoformat"):
                item["uploaded_at"] = ts.isoformat()
            item["event"] = item.get("kind")
            item["timestamp"] = item.get("uploaded_at")
            events.append(item)
        df = build_import_log_rows(events)
        records = df.to_dict(orient="records") if not df.empty else []
        for rec in records:
            val = rec.get("Строк")
            rec["Строк"] = None if pd.isna(val) else int(val)
        return {"items": events, "table": records}

    # ---------- «Обновить статусы» во внешнем Excel (7.5) ----------

    async def update_external_statuses(
        self, repo, data: bytes, filename: str = "file.xlsx"
    ) -> tuple[bytes, dict[str, Any]]:
        sheet_name, df, col = _find_kit_code_sheet(data)
        if sheet_name is None or df is None or col is None:
            raise PlanUploadError(
                "Не найдена колонка с шифрами ни на одном листе. "
                "Ожидался заголовок «Шифр РД» (или «Шифр комплекта», «Комплект»)."
            )
        sheets = await repo.load_sheets()
        statuses, metrics = kit_status_maps(sheets)
        resolved, unmatched = _apply_kit_statuses_resolved(
            df, col, statuses, metrics
        )
        sync_rows = await repo.list_sync_log(limit=1)
        sync_ts = None
        if sync_rows:
            entry = sync_rows[0]
            ts = entry.get("finished_at") or entry.get("started_at")
            sync_ts = ts.isoformat() if hasattr(ts, "isoformat") else ts
        out = xlsx_add_kit_status(
            io.BytesIO(data),
            sheet_name,
            col,
            statuses=statuses,
            status_col_name=KIT_STATUS_COL,
            sync_ts=sync_ts,
            metrics=metrics,
        )
        n_graded = int(resolved[KIT_STATUS_COL].isin(["A", "B", "C"]).sum())
        summary = {
            "sheet_name": sheet_name,
            "kit_col": col,
            "rows": int(len(resolved)),
            "graded": n_graded,
            "unmatched": unmatched,
        }
        out_name = f"{extract_filename(filename)} статусы.xlsx"
        return out, {"summary": summary, "filename": out_name}
