"""Доменные сущности CDE-tracker (строки данных, перенесённые из vitro-tracker)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class CdeSheetRow:
    """Строка листа/файла РД (порт `documents` vitro-tracker)."""

    id: int
    leaf: str = ""
    discipline: str | None = None
    section: str | None = None
    complex: str | None = None
    status: str | None = None
    revision: str | None = None
    dir_ref: str | None = None
    name: str | None = None
    status_date: str | None = None
    sheet_number: str | None = None
    vitro_guid: str | None = None
    vitro_version: int | None = None
    send_date: str | None = None
    workflow_id: int | None = None
    source: str = "vitrocad"

    def as_dict(self) -> dict[str, Any]:
        """Словарь для ядра (совместим с полями documents vitro-tracker)."""
        return {
            "id": self.id,
            "leaf": self.leaf,
            "discipline": self.discipline,
            "section": self.section,
            "complex": self.complex,
            "status": self.status,
            "revision": self.revision,
            "dir_ref": self.dir_ref,
            "name": self.name,
            "status_date": self.status_date,
            "sheet_number": self.sheet_number,
            "vitro_guid": self.vitro_guid,
            "vitro_version": self.vitro_version,
            "send_date": self.send_date,
            "workflow_id": self.workflow_id,
        }

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> CdeSheetRow:
        return cls(
            id=int(row["id"]),
            leaf=row.get("leaf") or "",
            discipline=row.get("discipline"),
            section=row.get("section"),
            complex=row.get("complex"),
            status=row.get("status"),
            revision=row.get("revision"),
            dir_ref=row.get("dir_ref"),
            name=row.get("name"),
            status_date=row.get("status_date"),
            sheet_number=row.get("sheet_number"),
            vitro_guid=row.get("vitro_guid"),
            vitro_version=row.get("vitro_version"),
            send_date=row.get("send_date"),
            workflow_id=row.get("workflow_id"),
            source=row.get("source") or "vitrocad",
        )


@dataclass(slots=True)
class CdeCommentRow:
    """Строка замечания (порт `comments` vitro-tracker)."""

    id: int
    doc_id: int
    comment: str | None = None
    status: str | None = None
    author: str | None = None
    created: str | None = None
    fix_date: str | None = None
    category: str | None = None
    category_date: str | None = None
    category_user: str | None = None
    category_version: int = 0
    category_updated_at: str | None = None
    vitro_group_num: float | None = None
    vitro_group_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "doc_id": self.doc_id,
            "comment": self.comment,
            "status": self.status,
            "author": self.author,
            "created": self.created,
            "fix_date": self.fix_date,
            "category": self.category,
            "category_date": self.category_date,
            "category_user": self.category_user,
            "category_version": self.category_version,
            "category_updated_at": self.category_updated_at,
            "vitro_group_num": self.vitro_group_num,
            "vitro_group_id": self.vitro_group_id,
        }

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> CdeCommentRow:
        return cls(
            id=int(row["id"]),
            doc_id=int(row["doc_id"]),
            comment=row.get("comment"),
            status=row.get("status"),
            author=row.get("author"),
            created=row.get("created"),
            fix_date=row.get("fix_date"),
            category=row.get("category"),
            category_date=row.get("category_date"),
            category_user=row.get("category_user"),
            category_version=int(row.get("category_version") or 0),
            category_updated_at=row.get("category_updated_at"),
            vitro_group_num=row.get("vitro_group_num"),
            vitro_group_id=row.get("vitro_group_id"),
        )


@dataclass(slots=True)
class CdeKitRow:
    """Комплект (порт `complexes` vitro-tracker)."""

    code: str
    name: str | None = None
    discipline: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "name": self.name, "discipline": self.discipline}

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> CdeKitRow:
        return cls(
            code=str(row["code"]),
            name=row.get("name"),
            discipline=row.get("discipline"),
        )


@dataclass(slots=True)
class CdeCatalogRow:
    """Расчётная строка активного замечания (`_load_all_categorized`)."""

    id: int
    doc_id: int
    comment: str | None
    status: str | None
    doc_status: str
    author: str | None
    discipline: str | None
    section: str | None
    complex: str | None
    sheet: str
    sheet_raw: str | None
    sheet_number: str | None
    sheet_name: str | None
    created: str | None
    fix_date: str | None
    category: str | None
    category_date: str | None
    category_user: str | None
    category_version: int
    due_date: str | None = None
    customer_due_date: str | None = None
    days_overdue_work: int = 0
    days_waiting_customer: int = 0
    wd_since_created: int = 0
    days_since_movement: int = 0
    holder: str = "other"
    our_status: str | None = None
    our_bucket: str | None = None
    customer_bucket: str | None = None
    category_flag: str = "other"
    vitro_guid: str | None = None
    vitro_version: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)
