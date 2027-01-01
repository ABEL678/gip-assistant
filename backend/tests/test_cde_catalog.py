"""Тесты DataCatalogService и регресс-сверка на эталонном дампе vitro.db."""

from __future__ import annotations

import os
import sqlite3
from datetime import date

import pytest

from backend.src.domain.cde.vitro_core import sheets
from backend.src.domain.services.cde_catalog_service import (
    DataCatalogService,
    classify_comment_status,
)

VITRO_DB = os.environ.get("CDE_ETALON_VITRO_DB", "")


class TestClassifyCommentStatus:
    def test_closed_and_completed_are_different(self) -> None:
        assert classify_comment_status("Закрыто") == "closed"
        assert classify_comment_status("Выполнено") == "completed"
        assert classify_comment_status("Аннулировано") == "annulled"
        assert classify_comment_status("Новое") == "active"
        assert classify_comment_status("") == "other"


class TestCatalog:
    def _sheets(self) -> list[dict]:
        return [
            {
                "id": 1,
                "leaf": "АТ-РД-КЖ1-С-00-1.1.pdf",
                "discipline": "02_КР",
                "section": "КР",
                "complex": "АТ-РД-КЖ1-С-00",
                "status": "B",
                "status_date": "2026-01-01",
                "sheet_number": "1.1",
                "name": "Лист 1",
                "revision": "1.0",
            },
        ]

    def _comments(self) -> list[dict]:
        return [
            {
                "id": 10,
                "doc_id": 1,
                "comment": "Замечание 1",
                "status": "Новое",
                "author": "Петров",
                "created": "2026-01-10",
                "fix_date": None,
                "category": None,
                "category_date": None,
                "category_user": None,
                "category_version": 0,
            },
            {
                "id": 11,
                "doc_id": 1,
                "comment": "Замечание 2",
                "status": "Выполнено",
                "author": "Петров",
                "created": "2026-01-01",
                "fix_date": "2026-01-20",
                "category": None,
                "category_date": None,
                "category_user": None,
                "category_version": 0,
            },
        ]

    def test_holder_and_buckets(self) -> None:
        svc = DataCatalogService()
        rows = svc.build_catalog(self._sheets(), self._comments(), today=date(2026, 3, 1))
        assert len(rows) == 2
        by_id = {r.id: r for r in rows}
        assert by_id[10].holder == "ours"
        assert by_id[10].our_bucket in {"≤10", "10–30", "30–90", ">90"}
        assert by_id[10].our_status == "new"
        assert by_id[11].holder == "customer"
        assert by_id[11].customer_bucket is not None

    def test_history_summary_separates_closed_and_completed(self) -> None:
        svc = DataCatalogService()
        comments = self._comments() + [
            {
                "id": 12,
                "doc_id": 1,
                "comment": "Закрыто заказчиком",
                "status": "Закрыто",
                "author": "Заказчик",
                "created": "2026-01-01",
                "fix_date": None,
                "category": None,
                "category_date": None,
                "category_user": None,
                "category_version": 0,
            }
        ]
        summary = svc.build_history_summary(self._sheets(), comments)
        assert len(summary) == 1
        row = summary[0]
        assert row["complex"] == "АТ-РД-КЖ1-С-00"
        assert row["total"] == 3
        assert row["closed"] == 1
        assert row["completed"] == 1
        assert row["annulled"] == 0
        assert row["active"] == 1


@pytest.fixture(scope="module")
def etalon() -> dict:
    """Эталонный дамп vitro.db (регресс-сверка со Streamlit)."""
    con = sqlite3.connect(f"file:{VITRO_DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        docs = [dict(r) for r in con.execute(
            "SELECT id, leaf, discipline, section, complex, status, revision, "
            "dir_ref, name, status_date, sheet_number, vitro_guid, vitro_version, "
            "send_date, workflow_id FROM documents"
        )]
        comments = [dict(r) for r in con.execute(
            "SELECT id, doc_id, comment, status, author, created, fix_date, "
            "category, category_date, category_user, category_version, "
            "category_updated_at, vitro_group_num, vitro_group_id FROM comments"
        )]
    finally:
        con.close()
    return {"docs": docs, "comments": comments}


@pytest.mark.skipif(not VITRO_DB, reason="эталонный дамп не задан (CDE_ETALON_VITRO_DB)")
class TestEtalon:
    """Регресс-сверка на реальном дампе vitro.db (эталон Streamlit)."""

    def test_counts_match_reference(self, etalon: dict) -> None:
        assert len(etalon["docs"]) == 12057
        assert len(etalon["comments"]) == 68217

    def test_unique_sheets_standard(self, etalon: dict) -> None:
        sheets.configure_source(lambda: etalon["docs"])
        try:
            uniq = sheets.unique_vitro_sheets(etalon["docs"])
            assert len(uniq) > 0
            # Валидные шифры и уникальность ключа (complex, sheet_number)
            keys = [
                (r.get("complex") or "", r.get("sheet_number") or r.get("id"))
                for r in uniq
            ]
            assert len(keys) == len(set(keys))
        finally:
            sheets.configure_source(lambda: [])

    def test_catalog_builds_on_real_data(self, etalon: dict) -> None:
        svc = DataCatalogService()
        rows = svc.build_catalog(etalon["docs"], etalon["comments"])
        assert len(rows) > 0
        holders = {r.holder for r in rows}
        assert holders <= {"ours", "customer", "customer_a", "annulled", "other"}

    def test_history_summary_has_separate_completed(self, etalon: dict) -> None:
        svc = DataCatalogService()
        summary = svc.build_history_summary(etalon["docs"], etalon["comments"])
        assert len(summary) > 0
        total_completed = sum(r["completed"] or 0 for r in summary)
        assert total_completed > 0
