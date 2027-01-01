"""Сверка снимков источников CDE-tracker (задача 9.3: Витрокад ↔ СОД).

Сравнивает два `SourceSnapshot`: счётчики (листы, уникальные листы, замечания,
комплекты), контрольные листы (ключи уникальных листов `sheet_key` по
`unique_vitro_sheets`) и идентификаторы замечаний. Чистый домен: без сети и БД —
снимки уже получены адаптерами; используется скриптом
`backend/scripts/compare_cde_sources.py` и тестами.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.src.domain.cde.source_port import SourceSnapshot
from backend.src.domain.cde.vitro_core.sheets import sheet_key, unique_vitro_sheets


def _sheet_label(row: dict[str, Any]) -> str:
    complex_code = str(row.get("complex") or "").strip()
    leaf = str(row.get("leaf") or "").strip()
    return f"{complex_code} · {leaf}" if leaf else complex_code


def _sheet_index(sheets: list[dict[str, Any]]) -> dict[tuple, str]:
    """Ключ уникального листа → подпись для отчёта (стандарт unique_vitro_sheets)."""
    return {sheet_key(row): _sheet_label(row) for row in unique_vitro_sheets(sheets)}


def _counts(snapshot: SourceSnapshot, unique_count: int) -> dict[str, int]:
    return {
        "sheets": len(snapshot.sheets),
        "unique_sheets": unique_count,
        "comments": len(snapshot.comments),
        "kits": len(snapshot.kits),
    }


@dataclass(slots=True)
class SourceComparison:
    """Результат сверки двух источников."""

    left_source: str
    right_source: str
    counts_left: dict[str, int]
    counts_right: dict[str, int]
    only_left_sheets: list[str] = field(default_factory=list)
    only_right_sheets: list[str] = field(default_factory=list)
    only_left_comments: list[int] = field(default_factory=list)
    only_right_comments: list[int] = field(default_factory=list)

    @property
    def counts_match(self) -> bool:
        return self.counts_left == self.counts_right

    @property
    def sheets_match(self) -> bool:
        return not self.only_left_sheets and not self.only_right_sheets

    @property
    def comments_match(self) -> bool:
        return not self.only_left_comments and not self.only_right_comments

    @property
    def matched(self) -> bool:
        return self.counts_match and self.sheets_match and self.comments_match

    def as_dict(self) -> dict[str, Any]:
        return {
            "left_source": self.left_source,
            "right_source": self.right_source,
            "counts_left": dict(self.counts_left),
            "counts_right": dict(self.counts_right),
            "only_left_sheets": list(self.only_left_sheets),
            "only_right_sheets": list(self.only_right_sheets),
            "only_left_comments": list(self.only_left_comments),
            "only_right_comments": list(self.only_right_comments),
            "matched": self.matched,
        }


def compare_snapshots(
    left: SourceSnapshot, right: SourceSnapshot
) -> SourceComparison:
    """Сравнить два снимка источников: счётчики, контрольные листы, замечания."""
    left_sheets = _sheet_index(left.sheets)
    right_sheets = _sheet_index(right.sheets)
    left_comment_ids = {
        int(row["id"]) for row in left.comments if row.get("id") is not None
    }
    right_comment_ids = {
        int(row["id"]) for row in right.comments if row.get("id") is not None
    }
    left_keys = set(left_sheets)
    right_keys = set(right_sheets)
    return SourceComparison(
        left_source=left.source,
        right_source=right.source,
        counts_left=_counts(left, len(left_sheets)),
        counts_right=_counts(right, len(right_sheets)),
        only_left_sheets=sorted(left_sheets[k] for k in left_keys - right_keys),
        only_right_sheets=sorted(right_sheets[k] for k in right_keys - left_keys),
        only_left_comments=sorted(left_comment_ids - right_comment_ids),
        only_right_comments=sorted(right_comment_ids - left_comment_ids),
    )


_COUNT_LABELS = {
    "sheets": "Листов (строк документов)",
    "unique_sheets": "Уникальных листов",
    "comments": "Замечаний",
    "kits": "Комплектов",
}


def report_lines(cmp: SourceComparison, *, limit: int = 20) -> list[str]:
    """Человекочитаемый отчёт сверки (для консоли и протокола пилота)."""
    left, right = cmp.left_source, cmp.right_source
    lines = [f"Сверка источников CDE-tracker: {left} ↔ {right}"]
    for key, label in _COUNT_LABELS.items():
        a = cmp.counts_left.get(key, 0)
        b = cmp.counts_right.get(key, 0)
        mark = "OK" if a == b else "РАСХОЖДЕНИЕ"
        lines.append(f"  {label}: {left}={a}, {right}={b} — {mark}")

    diffs = (
        (f"Только в {left} (листы)", cmp.only_left_sheets),
        (f"Только в {right} (листы)", cmp.only_right_sheets),
        (f"Только в {left} (замечания, id)", cmp.only_left_comments),
        (f"Только в {right} (замечания, id)", cmp.only_right_comments),
    )
    for title, items in diffs:
        if not items:
            continue
        lines.append(f"  {title}: {len(items)}")
        for item in items[:limit]:
            lines.append(f"    - {item}")
        if len(items) > limit:
            lines.append(f"    … ещё {len(items) - limit}")

    lines.append(
        "ИТОГ: " + ("данные совпадают" if cmp.matched else "ЕСТЬ РАСХОЖДЕНИЯ")
    )
    return lines
