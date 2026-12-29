"""Разовый импорт существующей БД vitro-tracker (data/vitro.db) в PostgreSQL.

Переносит срез: документы (cde_sheets), замечания с категориями
(cde_comments), комплекты (cde_kits), снимки истории (cde_history_status,
cde_history_summary), план выдачи (cde_plan_kits, cde_plan_drawings),
правило исключений (cde_ui_exclusions).

Запуск (из корня репозитория, с настроенным DATABASE_URL / .env):
    python -m backend.scripts.import_cde_vitro_db --sqlite path/to/vitro.db

Безопасность: по умолчанию только ЧТЕНИЕ SQLite (mode=ro), бэкап PostgreSQL
перед накатом — на стороне оператора. Импорт идемпотентен: использует
upsert по первичным ключам; при --replace очищает cde_sheets/cde_comments
перед записью.
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
from pathlib import Path
from typing import Any

from backend.src.adapters.db.models.cde import (
    CdeHistoryStatusModel,
    CdeHistorySummaryModel,
    CdePlanDrawingModel,
    CdePlanKitModel,
    CdeUiExclusionModel,
)
from backend.src.adapters.db.repositories.cde_repository import SqlAlchemyCdeRepository
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.cde.entities import CdeCommentRow, CdeKitRow, CdeSheetRow

_DOC_COLS = (
    "id, leaf, discipline, section, complex, status, revision, dir_ref, name, "
    "status_date, sheet_number, vitro_guid, vitro_version, send_date, workflow_id"
)
_COMMENT_COLS = (
    "id, doc_id, comment, status, author, created, fix_date, category, "
    "category_date, category_user, category_version, category_updated_at, "
    "vitro_group_num, vitro_group_id"
)


def read_sqlite(path: str) -> dict[str, list[dict[str, Any]]]:
    """Читает таблицы vitro.db в режиме только чтения."""
    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        data: dict[str, list[dict[str, Any]]] = {}
        data["documents"] = [dict(r) for r in con.execute(f"SELECT {_DOC_COLS} FROM documents")]
        data["comments"] = [dict(r) for r in con.execute(f"SELECT {_COMMENT_COLS} FROM comments")]
        data["complexes"] = [dict(r) for r in con.execute("SELECT code, name, discipline FROM complexes")]
        data["history_status"] = [
            dict(r)
            for r in con.execute(
                "SELECT snapshot_date, comment_id, status, complex FROM history_status"
            )
        ]
        data["history_summary"] = [
            dict(r)
            for r in con.execute(
                "SELECT snapshot_date, complex, total, closed, annulled, active, percent "
                "FROM history_summary"
            )
        ]
        data["plan_kits"] = [
            dict(r)
            for r in con.execute(
                "SELECT code, name, discipline, section, plan_status, due_date, "
                "due_comment, updated_at, updated_by FROM plan_kits"
            )
        ]
        data["plan_drawings"] = [
            dict(r)
            for r in con.execute(
                "SELECT id, kit_code, sheet_no, title, discipline, section, qty, "
                "planned_date, source, source_file, uploaded_at, uploaded_by "
                "FROM plan_drawings"
            )
        ]
        data["ui_exclusions"] = [
            dict(r) for r in con.execute("SELECT kind, value, created_at, created_by FROM ui_exclusions")
        ]
        return data
    finally:
        con.close()


async def import_to_db(path: str, *, replace: bool = False) -> dict[str, tuple[int, int]]:
    """Импорт дампа в PostgreSQL. Возвращает счётчики по сущностям."""
    data = read_sqlite(path)
    stats: dict[str, tuple[int, int]] = {}

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyCdeRepository(session)

        if replace:
            await repo.clear_sheets_and_comments()

        sheet_rows = [CdeSheetRow.from_mapping(r) for r in data["documents"]]
        stats["sheets"] = await repo.save_sheets(sheet_rows)

        comment_rows = [CdeCommentRow.from_mapping(r) for r in data["comments"]]
        stats["comments"] = await repo.save_comments(comment_rows)

        kit_rows = [CdeKitRow.from_mapping(r) for r in data["complexes"]]
        stats["kits"] = await repo.save_kits(kit_rows)

        # Снимки истории
        for r in data["history_status"]:
            session.add(
                CdeHistoryStatusModel(
                    snapshot_date=str(r["snapshot_date"]),
                    comment_id=int(r["comment_id"]),
                    status=r.get("status"),
                    complex=r.get("complex"),
                )
            )
        for r in data["history_summary"]:
            session.add(
                CdeHistorySummaryModel(
                    snapshot_date=str(r["snapshot_date"]),
                    complex=str(r["complex"]),
                    total=r.get("total"),
                    closed=r.get("closed"),
                    completed=None,  # в исходном дампе «Закрыто» и «Выполнено» смешаны
                    annulled=r.get("annulled"),
                    active=r.get("active"),
                    percent=r.get("percent"),
                )
            )
        for r in data["plan_kits"]:
            session.add(CdePlanKitModel(**{k: r.get(k) for k in _PLAN_KIT_KEYS}))
        for r in data["plan_drawings"]:
            session.add(
                CdePlanDrawingModel(
                    id=r.get("id"),
                    kit_code=r.get("kit_code"),
                    sheet_no=r.get("sheet_no"),
                    title=r.get("title"),
                    discipline=r.get("discipline"),
                    section=r.get("section"),
                    qty=r.get("qty"),
                    planned_date=r.get("planned_date"),
                    source=r.get("source"),
                    source_file=r.get("source_file"),
                    uploaded_at=r.get("uploaded_at"),
                    uploaded_by=r.get("uploaded_by"),
                )
            )
        for r in data["ui_exclusions"]:
            session.add(
                CdeUiExclusionModel(
                    kind=r.get("kind") or "",
                    value=r.get("value") or "",
                    created_by=r.get("created_by"),
                )
            )
        await session.flush()
        stats["history_status"] = (len(data["history_status"]), 0)
        stats["history_summary"] = (len(data["history_summary"]), 0)
        stats["plan_kits"] = (len(data["plan_kits"]), 0)
        stats["plan_drawings"] = (len(data["plan_drawings"]), 0)
        stats["ui_exclusions"] = (len(data["ui_exclusions"]), 0)

        counts = await repo.get_counts()
        assert counts["sheets"] == len(sheet_rows), counts
        assert counts["comments"] == len(comment_rows), counts

    return stats


_PLAN_KIT_KEYS = (
    "code",
    "name",
    "discipline",
    "section",
    "plan_status",
    "due_date",
    "due_comment",
    "updated_at",
    "updated_by",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Импорт дампа vitro-tracker в PostgreSQL")
    parser.add_argument("--sqlite", required=True, help="Путь к data/vitro.db")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Очистить cde_sheets/cde_comments перед записью",
    )
    return parser.parse_args()


async def _amain() -> None:
    args = _parse_args()
    stats = await import_to_db(args.sqlite, replace=args.replace)
    for name, (created, updated) in stats.items():
        print(f"{name}: создано {created}, обновлено {updated}")


if __name__ == "__main__":
    asyncio.run(_amain())
