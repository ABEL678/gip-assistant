"""SQLAlchemy-реализация CdeRepository (change cde-tracker).

Репозиторий привязан к проекту ГИП-Ассистента (`project_id`): все чтения
и записи фильтруются/проставляются `project_id`, данные CDE-tracker живут
в общей БД ГИП-Ассистента вместе с `projects`, `users`, ролями и миграциями.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.cde import (
    CdeCommentModel,
    CdeKitModel,
    CdePlanDrawingModel,
    CdePlanKitModel,
    CdePlanUploadLogModel,
    CdeSheetModel,
    CdeSyncLogModel,
)
from backend.src.domain.cde.entities import (
    CdeCommentRow,
    CdeKitRow,
    CdeSheetRow,
)
from backend.src.domain.cde.ports import CdeRepository

_CHUNK = 500


def _chunks(rows: list[Any], size: int = _CHUNK):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


class SqlAlchemyCdeRepository(CdeRepository):
    """Данные CDE-tracker проекта в PostgreSQL (листы, замечания, комплекты)."""

    def __init__(self, session: AsyncSession, project_id: UUID) -> None:
        self._session = session
        self._project_id = project_id

    # ---------- Чтение ----------

    async def load_sheets(self) -> list[CdeSheetRow]:
        result = await self._session.execute(
            select(CdeSheetModel)
            .where(CdeSheetModel.project_id == self._project_id)
            .order_by(CdeSheetModel.id)
        )
        return [self._sheet_to_domain(m) for m in result.scalars().all()]

    async def load_comments(self) -> list[CdeCommentRow]:
        result = await self._session.execute(
            select(CdeCommentModel)
            .where(CdeCommentModel.project_id == self._project_id)
            .order_by(CdeCommentModel.id)
        )
        return [self._comment_to_domain(m) for m in result.scalars().all()]

    async def load_kits(self) -> list[CdeKitRow]:
        result = await self._session.execute(
            select(CdeKitModel)
            .where(CdeKitModel.project_id == self._project_id)
            .order_by(CdeKitModel.code)
        )
        return [
            CdeKitRow(code=m.code, name=m.name, discipline=m.discipline)
            for m in result.scalars().all()
        ]

    async def get_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for name, model in (
            ("sheets", CdeSheetModel),
            ("comments", CdeCommentModel),
            ("kits", CdeKitModel),
        ):
            cnt = await self._session.scalar(
                select(func.count())
                .select_from(model)
                .where(model.project_id == self._project_id)
            )
            out[name] = int(cnt or 0)
        return out

    # ---------- Запись ----------

    async def save_sheets(self, rows: list[CdeSheetRow]) -> tuple[int, int]:
        if not rows:
            return 0, 0
        ids = [r.id for r in rows]
        existing = await self._existing_ids(CdeSheetModel, ids)
        created = sum(1 for i in ids if i not in existing)
        values = [
            {
                "id": r.id,
                "project_id": self._project_id,
                "source": r.source,
                "leaf": r.leaf,
                "discipline": r.discipline,
                "section": r.section,
                "complex": r.complex,
                "status": r.status,
                "revision": r.revision,
                "dir_ref": r.dir_ref,
                "name": r.name,
                "status_date": r.status_date,
                "sheet_number": r.sheet_number,
                "vitro_guid": r.vitro_guid,
                "vitro_version": r.vitro_version,
                "send_date": r.send_date,
                "workflow_id": r.workflow_id,
            }
            for r in rows
        ]
        for chunk in _chunks(values):
            stmt = pg_insert(CdeSheetModel).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[CdeSheetModel.id],
                set_={
                    "leaf": stmt.excluded.leaf,
                    "discipline": stmt.excluded.discipline,
                    "section": stmt.excluded.section,
                    "complex": stmt.excluded.complex,
                    "status": stmt.excluded.status,
                    "revision": stmt.excluded.revision,
                    "dir_ref": stmt.excluded.dir_ref,
                    "name": stmt.excluded.name,
                    "status_date": stmt.excluded.status_date,
                    "sheet_number": stmt.excluded.sheet_number,
                    "vitro_guid": stmt.excluded.vitro_guid,
                    "vitro_version": stmt.excluded.vitro_version,
                    "send_date": stmt.excluded.send_date,
                    "workflow_id": stmt.excluded.workflow_id,
                },
            )
            await self._session.execute(stmt)
        await self._session.flush()
        return created, len(rows) - created

    async def save_comments(self, rows: list[CdeCommentRow]) -> tuple[int, int]:
        if not rows:
            return 0, 0
        ids = [r.id for r in rows]
        existing = await self._existing_ids(CdeCommentModel, ids)
        created = sum(1 for i in ids if i not in existing)
        values = [
            {
                "id": r.id,
                "project_id": self._project_id,
                "doc_id": r.doc_id,
                "comment": r.comment,
                "status": r.status,
                "author": r.author,
                "created": r.created,
                "fix_date": r.fix_date,
                "category": r.category,
                "category_date": r.category_date,
                "category_user": r.category_user,
                "category_version": r.category_version,
                "category_updated_at": r.category_updated_at,
                "vitro_group_num": r.vitro_group_num,
                "vitro_group_id": r.vitro_group_id,
            }
            for r in rows
        ]
        for chunk in _chunks(values):
            stmt = pg_insert(CdeCommentModel).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[CdeCommentModel.id],
                set_={
                    "doc_id": stmt.excluded.doc_id,
                    "comment": stmt.excluded.comment,
                    "status": stmt.excluded.status,
                    "author": stmt.excluded.author,
                    "created": stmt.excluded.created,
                    "fix_date": stmt.excluded.fix_date,
                    "category": stmt.excluded.category,
                    "category_date": stmt.excluded.category_date,
                    "category_user": stmt.excluded.category_user,
                    "category_version": stmt.excluded.category_version,
                    "category_updated_at": stmt.excluded.category_updated_at,
                    "vitro_group_num": stmt.excluded.vitro_group_num,
                    "vitro_group_id": stmt.excluded.vitro_group_id,
                },
            )
            await self._session.execute(stmt)
        await self._session.flush()
        return created, len(rows) - created

    async def save_kits(self, rows: list[CdeKitRow]) -> tuple[int, int]:
        if not rows:
            return 0, 0
        codes = [r.code for r in rows]
        existing = await self._existing_codes(codes)
        created = sum(1 for i in codes if i not in existing)
        values = [
            {
                "project_id": self._project_id,
                "code": r.code,
                "name": r.name,
                "discipline": r.discipline,
            }
            for r in rows
        ]
        for chunk in _chunks(values):
            stmt = pg_insert(CdeKitModel).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[CdeKitModel.project_id, CdeKitModel.code],
                set_={
                    "name": stmt.excluded.name,
                    "discipline": stmt.excluded.discipline,
                },
            )
            await self._session.execute(stmt)
        await self._session.flush()
        return created, len(rows) - created

    async def update_category(
        self, comment_id: int, category: str, user: str, expected_version: int
    ) -> bool:
        now = datetime.now(UTC).isoformat()
        stmt = (
            update(CdeCommentModel)
            .where(
                CdeCommentModel.id == comment_id,
                CdeCommentModel.project_id == self._project_id,
                CdeCommentModel.category_version == expected_version,
            )
            .values(
                category=category,
                category_user=user,
                category_date=now[:10],
                category_updated_at=now,
                category_version=CdeCommentModel.category_version + 1,
            )
        )
        res = await self._session.execute(stmt)
        await self._session.flush()
        return bool(res.rowcount)

    async def log_sync(self, entry: dict[str, Any]) -> None:
        payload = dict(entry)
        payload["project_id"] = self._project_id
        model = CdeSyncLogModel(**payload)
        self._session.add(model)
        await self._session.flush()

    async def list_sync_log(self, limit: int = 50) -> list[dict[str, Any]]:
        result = await self._session.execute(
            select(CdeSyncLogModel)
            .where(CdeSyncLogModel.project_id == self._project_id)
            .order_by(CdeSyncLogModel.started_at.desc())
            .limit(limit)
        )
        out: list[dict[str, Any]] = []
        for m in result.scalars().all():
            out.append(
                {
                    "id": m.id,
                    "project_id": m.project_id,
                    "started_at": m.started_at,
                    "finished_at": m.finished_at,
                    "source": m.source,
                    "mode": m.mode,
                    "status": m.status,
                    "created": m.created,
                    "updated": m.updated,
                    "errors": m.errors,
                    "changed": m.changed,
                    "insecure_tls": m.insecure_tls,
                    "message": m.message,
                }
            )
        return out

    # ---------- План выдачи комплектов ----------

    async def load_plan_kits(self) -> list[dict[str, Any]]:
        result = await self._session.execute(
            select(CdePlanKitModel)
            .where(CdePlanKitModel.project_id == self._project_id)
            .order_by(CdePlanKitModel.code)
        )
        return [
            {
                "code": m.code,
                "name": m.name,
                "discipline": m.discipline,
                "section": m.section,
                "plan_status": m.plan_status,
                "due_date": m.due_date,
                "due_comment": m.due_comment,
                "updated_at": m.updated_at,
                "updated_by": m.updated_by,
            }
            for m in result.scalars().all()
        ]

    async def load_plan_drawings(self) -> list[dict[str, Any]]:
        result = await self._session.execute(
            select(CdePlanDrawingModel)
            .where(CdePlanDrawingModel.project_id == self._project_id)
            .order_by(CdePlanDrawingModel.kit_code, CdePlanDrawingModel.id)
        )
        return [
            {
                "id": m.id,
                "kit_code": m.kit_code,
                "sheet_no": m.sheet_no,
                "title": m.title,
                "discipline": m.discipline,
                "section": m.section,
                "qty": m.qty,
                "planned_date": m.planned_date,
                "source": m.source,
                "source_file": m.source_file,
                "uploaded_at": m.uploaded_at,
                "uploaded_by": m.uploaded_by,
            }
            for m in result.scalars().all()
        ]

    async def upsert_plan_kits(
        self, rows: list[dict[str, Any]], user: str
    ) -> int:
        if not rows:
            return 0
        now = datetime.now(UTC).isoformat()
        values = [
            {
                "project_id": self._project_id,
                "code": str(r.get("code") or "").strip(),
                "name": r.get("name") or "",
                "discipline": r.get("discipline") or "",
                "section": r.get("section") or "",
                "plan_status": r.get("plan_status") or "",
                "due_date": r.get("due_date") or None,
                "due_comment": r.get("due_comment") or "",
                "updated_at": now,
                "updated_by": user,
            }
            for r in rows
            if str(r.get("code") or "").strip()
        ]
        if not values:
            return 0
        for chunk in _chunks(values):
            stmt = pg_insert(CdePlanKitModel).values(chunk)
            excluded = stmt.excluded
            stmt = stmt.on_conflict_do_update(
                index_elements=[
                    CdePlanKitModel.project_id,
                    CdePlanKitModel.code,
                ],
                set_={
                    "name": func.coalesce(
                        func.nullif(excluded.name, ""),
                        CdePlanKitModel.name,
                        literal(""),
                    ),
                    "discipline": func.coalesce(
                        func.nullif(excluded.discipline, ""),
                        CdePlanKitModel.discipline,
                        literal(""),
                    ),
                    "section": func.coalesce(
                        func.nullif(excluded.section, ""),
                        CdePlanKitModel.section,
                        literal(""),
                    ),
                    "plan_status": func.coalesce(
                        func.nullif(excluded.plan_status, ""),
                        CdePlanKitModel.plan_status,
                        literal(""),
                    ),
                    "due_date": func.coalesce(
                        excluded.due_date, CdePlanKitModel.due_date
                    ),
                    "due_comment": func.coalesce(
                        func.nullif(excluded.due_comment, ""),
                        CdePlanKitModel.due_comment,
                        literal(""),
                    ),
                    "updated_at": excluded.updated_at,
                    "updated_by": excluded.updated_by,
                },
            )
            await self._session.execute(stmt)
        await self._session.flush()
        return len(values)

    async def delete_plan_kits(self, codes: list[str]) -> int:
        if not codes:
            return 0
        existing = await self._existing_plan_codes(codes)
        if not existing:
            return 0
        existing_list = sorted(existing)
        await self._session.execute(
            delete(CdePlanDrawingModel).where(
                CdePlanDrawingModel.project_id == self._project_id,
                CdePlanDrawingModel.kit_code.in_(existing_list),
            )
        )
        await self._session.execute(
            delete(CdePlanKitModel).where(
                CdePlanKitModel.project_id == self._project_id,
                CdePlanKitModel.code.in_(existing_list),
            )
        )
        await self._session.flush()
        return len(existing_list)

    async def replace_plan_drawings_for_kits(
        self, rows: list[dict[str, Any]], user: str
    ) -> int:
        if not rows:
            return 0
        now = datetime.now(UTC).isoformat()
        kit_codes = sorted(
            {str(r["kit_code"]).strip() for r in rows if r.get("kit_code")}
        )
        if not kit_codes:
            return 0
        # Комплекты, отсутствующие в плане, добавляем заглушками
        stub_values = [
            {
                "project_id": self._project_id,
                "code": code,
                "updated_at": now,
                "updated_by": user,
            }
            for code in kit_codes
        ]
        for chunk in _chunks(stub_values):
            stmt = pg_insert(CdePlanKitModel).values(chunk)
            stmt = stmt.on_conflict_do_nothing(
                index_elements=[
                    CdePlanKitModel.project_id,
                    CdePlanKitModel.code,
                ]
            )
            await self._session.execute(stmt)
        await self._session.execute(
            delete(CdePlanDrawingModel).where(
                CdePlanDrawingModel.project_id == self._project_id,
                CdePlanDrawingModel.kit_code.in_(kit_codes),
            )
        )
        values = [
            {
                "project_id": self._project_id,
                "kit_code": str(r["kit_code"]).strip(),
                "sheet_no": r.get("sheet_no") or "",
                "title": r.get("title") or "",
                "discipline": r.get("discipline") or "",
                "section": r.get("section") or "",
                "qty": int(r.get("qty") or 1),
                "planned_date": r.get("planned_date"),
                "source": "excel",
                "source_file": r.get("source_file") or "",
                "uploaded_at": now,
                "uploaded_by": user,
            }
            for r in rows
        ]
        for chunk in _chunks(values):
            stmt = pg_insert(CdePlanDrawingModel).values(chunk)
            await self._session.execute(stmt)
        await self._session.flush()
        return len(values)

    async def update_plan_due_dates(
        self, changes: dict[str, str | None], user: str
    ) -> int:
        if not changes:
            return 0
        now = datetime.now(UTC).isoformat()
        updated = 0
        for code, iso in changes.items():
            res = await self._session.execute(
                update(CdePlanKitModel)
                .where(
                    CdePlanKitModel.project_id == self._project_id,
                    CdePlanKitModel.code == code,
                )
                .values(due_date=iso, updated_at=now, updated_by=user)
            )
            updated += int(res.rowcount or 0)
        await self._session.flush()
        return updated

    async def clear_plan(self) -> None:
        await self._session.execute(
            delete(CdePlanDrawingModel).where(
                CdePlanDrawingModel.project_id == self._project_id
            )
        )
        await self._session.execute(
            delete(CdePlanKitModel).where(
                CdePlanKitModel.project_id == self._project_id
            )
        )
        await self._session.flush()

    async def log_plan_upload(self, entry: dict[str, Any]) -> None:
        payload = dict(entry)
        payload["project_id"] = self._project_id
        self._session.add(CdePlanUploadLogModel(**payload))
        await self._session.flush()

    async def list_plan_upload_log(
        self, limit: int = 30
    ) -> list[dict[str, Any]]:
        result = await self._session.execute(
            select(CdePlanUploadLogModel)
            .where(CdePlanUploadLogModel.project_id == self._project_id)
            .order_by(
                CdePlanUploadLogModel.uploaded_at.desc(),
                CdePlanUploadLogModel.id.desc(),
            )
            .limit(limit)
        )
        return [
            {
                "id": m.id,
                "uploaded_at": m.uploaded_at,
                "uploaded_by": m.uploaded_by,
                "filename": m.filename,
                "kind": m.kind,
                "rows": m.rows,
                "status": m.status,
                "message": m.message,
            }
            for m in result.scalars().all()
        ]

    # ---------- Служебные ----------

    async def _existing_plan_codes(self, codes: list[str]) -> set[str]:
        existing: set[str] = set()
        for chunk in _chunks(codes):
            result = await self._session.execute(
                select(CdePlanKitModel.code).where(
                    CdePlanKitModel.project_id == self._project_id,
                    CdePlanKitModel.code.in_(chunk),
                )
            )
            existing.update(result.scalars().all())
        return existing

    async def _existing_ids(self, model, ids: list[Any]) -> set[Any]:
        existing: set[Any] = set()
        for chunk in _chunks(ids):
            result = await self._session.execute(
                select(model.id).where(
                    model.project_id == self._project_id,
                    model.id.in_(chunk),
                )
            )
            existing.update(result.scalars().all())
        return existing

    async def _existing_codes(self, codes: list[str]) -> set[str]:
        existing: set[str] = set()
        for chunk in _chunks(codes):
            result = await self._session.execute(
                select(CdeKitModel.code).where(
                    CdeKitModel.project_id == self._project_id,
                    CdeKitModel.code.in_(chunk),
                )
            )
            existing.update(result.scalars().all())
        return existing

    async def clear_sheets_and_comments(self) -> None:
        """Удалить срез листов/замечаний проекта (полная перезапись при импорте)."""
        await self._session.execute(
            delete(CdeCommentModel).where(
                CdeCommentModel.project_id == self._project_id
            )
        )
        await self._session.execute(
            delete(CdeSheetModel).where(CdeSheetModel.project_id == self._project_id)
        )
        await self._session.flush()

    @staticmethod
    def _sheet_to_domain(m: CdeSheetModel) -> CdeSheetRow:
        return CdeSheetRow(
            id=m.id,
            leaf=m.leaf or "",
            discipline=m.discipline,
            section=m.section,
            complex=m.complex,
            status=m.status,
            revision=m.revision,
            dir_ref=m.dir_ref,
            name=m.name,
            status_date=m.status_date,
            sheet_number=m.sheet_number,
            vitro_guid=m.vitro_guid,
            vitro_version=m.vitro_version,
            send_date=m.send_date,
            workflow_id=m.workflow_id,
            source=m.source or "vitrocad",
        )

    @staticmethod
    def _comment_to_domain(m: CdeCommentModel) -> CdeCommentRow:
        return CdeCommentRow(
            id=m.id,
            doc_id=m.doc_id,
            comment=m.comment,
            status=m.status,
            author=m.author,
            created=m.created,
            fix_date=m.fix_date,
            category=m.category,
            category_date=m.category_date,
            category_user=m.category_user,
            category_version=int(m.category_version or 0),
            category_updated_at=m.category_updated_at,
            vitro_group_num=m.vitro_group_num,
            vitro_group_id=m.vitro_group_id,
        )

