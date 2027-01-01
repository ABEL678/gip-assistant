"""Тесты сверки источников CDE-tracker (задача 9.3, Витрокад ↔ СОД)."""

from __future__ import annotations

import pytest

from backend.src.domain.cde.source_port import SourceSnapshot
from backend.src.domain.services.cde_source_compare import (
    compare_snapshots,
    report_lines,
)


def _snap(
    *,
    source: str,
    sheets: list[dict] | None = None,
    comments: list[dict] | None = None,
    kits: list[dict] | None = None,
) -> SourceSnapshot:
    return SourceSnapshot(
        sheets=sheets or [],
        comments=comments or [],
        kits=kits or [],
        source=source,
    )


def _sheet(
    id: int,
    *,
    complex_code: str = "АТ-РД-КЖ1-1-00",
    leaf: str = "АТ-РД-КЖ1-1-00-1.pdf",
    sheet_number: str = "1",
    status_date: str = "2026-01-10",
) -> dict:
    return {
        "id": id,
        "complex": complex_code,
        "leaf": leaf,
        "sheet_number": sheet_number,
        "status_date": status_date,
    }


def test_identical_snapshots_match() -> None:
    left = _snap(
        source="vitrocad",
        sheets=[_sheet(1)],
        comments=[{"id": 10, "status": "Новое"}, {"id": 11, "status": "Закрыто"}],
        kits=[{"code": "АТ-РД-КЖ1-1-00"}],
    )
    right = _snap(
        source="streamcad",
        sheets=[_sheet(1)],
        comments=[{"id": 10, "status": "Новое"}, {"id": 11, "status": "Закрыто"}],
        kits=[{"code": "АТ-РД-КЖ1-1-00"}],
    )
    cmp = compare_snapshots(left, right)
    assert cmp.matched is True
    assert cmp.counts_left == {
        "sheets": 1,
        "unique_sheets": 1,
        "comments": 2,
        "kits": 1,
    }
    assert cmp.counts_right == cmp.counts_left
    lines = report_lines(cmp)
    assert any("данные совпадают" in line for line in lines)


def test_counts_and_control_sheets_detect_differences() -> None:
    left = _snap(
        source="vitrocad",
        sheets=[
            _sheet(1, leaf="АТ-РД-КЖ1-1-00-1.pdf"),
            _sheet(2, leaf="АТ-РД-КЖ1-1-00-2.pdf", sheet_number="2"),
        ],
        comments=[{"id": 10}],
    )
    right = _snap(
        source="streamcad",
        sheets=[
            _sheet(1, leaf="АТ-РД-КЖ1-1-00-1.pdf"),
            _sheet(3, leaf="АТ-РД-КЖ1-1-00-3.pdf", sheet_number="3"),
        ],
        comments=[{"id": 10}, {"id": 12}],
    )
    cmp = compare_snapshots(left, right)
    assert cmp.matched is False
    assert cmp.sheets_match is False
    assert cmp.comments_match is False
    assert cmp.counts_left["sheets"] == cmp.counts_right["sheets"] == 2
    assert cmp.counts_left["unique_sheets"] == 2
    assert any("АТ-РД-КЖ1-1-00" in s and "2.pdf" in s for s in cmp.only_left_sheets)
    assert any("3.pdf" in s for s in cmp.only_right_sheets)
    assert cmp.only_right_comments == [12]
    assert cmp.only_left_comments == []
    lines = report_lines(cmp)
    assert any("ЕСТЬ РАСХОЖДЕНИЯ" in line for line in lines)
    assert any("Только в vitrocad (листы): 1" in line for line in lines)


def test_unique_sheets_dedupes_revisions_like_vitro_core() -> None:
    # В Витрокаде две ревизии одного листа, в СОД — только актуальная.
    left = _snap(
        source="vitrocad",
        sheets=[
            _sheet(1, status_date="2026-01-10"),
            _sheet(2, status_date="2026-02-10"),
        ],
        comments=[{"id": 10}],
    )
    right = _snap(
        source="streamcad",
        sheets=[_sheet(2, status_date="2026-02-10")],
        comments=[{"id": 10}],
    )
    cmp = compare_snapshots(left, right)
    assert cmp.counts_left["sheets"] == 2
    assert cmp.counts_left["unique_sheets"] == 1
    assert cmp.counts_right["unique_sheets"] == 1
    # контрольные листы совпадают, расходятся только исходные счётчики строк
    assert cmp.sheets_match is True
    assert cmp.counts_match is False
    assert cmp.matched is False


def test_report_limits_long_difference_lists() -> None:
    left = _snap(
        source="vitrocad",
        comments=[{"id": i} for i in range(1, 31)],
    )
    right = _snap(source="streamcad", comments=[])
    cmp = compare_snapshots(left, right)
    lines = report_lines(cmp, limit=5)
    shown = [line for line in lines if line.startswith("    - ")]
    assert len(shown) == 5
    assert any("ещё 25" in line for line in lines)


def test_compare_is_pure_and_keeps_input_unchanged() -> None:
    sheets = [_sheet(1)]
    left = _snap(source="vitrocad", sheets=sheets, comments=[{"id": 1}])
    right = _snap(source="streamcad", sheets=[_sheet(1)], comments=[{"id": 1}])
    before = [dict(row) for row in sheets]
    compare_snapshots(left, right)
    assert sheets == before


@pytest.mark.parametrize("source_pair", [("vitrocad", "streamcad")])
def test_comparison_reports_both_sources(source_pair: tuple[str, str]) -> None:
    left_src, right_src = source_pair
    cmp = compare_snapshots(_snap(source=left_src), _snap(source=right_src))
    assert cmp.left_source == left_src
    assert cmp.right_source == right_src
    assert cmp.matched is True
    data = cmp.as_dict()
    assert data["matched"] is True
    assert data["left_source"] == left_src and data["right_source"] == right_src
