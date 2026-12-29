"""SQLAlchemy-реализация CdeRepository (change cde-tracker)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.cde import (
    CdeCommentModel,
    CdeKitModel,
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
    """Данные CDE-tracker в PostgreSQL (листы, замечания, комплекты, журнал)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---------- Чтение ----------

    async def load_sheets(self) -> list[CdeSheetRow]:
        result = await self._session.execute(select(CdeSheetModel).order_by(CdeSheetModel.id))
        return [self._sheet_to_domain(m) for m in result.scalars().all()]

    async def load_comments(self) -> list[CdeCommentRow]:
        result = await self._session.execute(
            select(CdeCommentModel).order_by(CdeCommentModel.id)
        )
        return [self._comment_to_domain(m) for m in result.scalars().all()]

    async def load_kits(self) -> list[CdeKitRow]:
        result = await self._session.execute(select(CdeKitModel).order_by(CdeKitModel.code))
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
            cnt = await self._session.scalar(select(func.count()).select_from(model))
            out[name] = int(cnt or 0)
        return out

    # ---------- Запись ----------

    async def save_sheets(self, rows: list[CdeSheetRow]) -> tuple[int, int]:
        if not rows:
            return 0, 0
        ids = [r.id for r in rows]
        existing = await self._existing_ids(CdeSheetModel.id, ids)
        created = sum(1 for i in ids if i not in existing)
        values = [
            {
                "id": r.id,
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
        existing = await self._existing_ids(CdeCommentModel.id, ids)
        created = sum(1 for i in ids if i not in existing)
        values = [
            {
                "id": r.id,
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
        existing = await self._existing_ids(CdeKitModel.code, codes)
        created = sum(1 for i in codes if i not in existing)
        values = [
            {"code": r.code, "name": r.name, "discipline": r.discipline}
            for r in rows
        ]
        for chunk in _chunks(values):
            stmt = pg_insert(CdeKitModel).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[CdeKitModel.code],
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
        model = CdeSyncLogModel(**entry)
        self._session.add(model)
        await self._session.flush()

    async def list_sync_log(self, limit: int = 50) -> list[dict[str, Any]]:
        result = await self._session.execute(
            select(CdeSyncLogModel).order_by(CdeSyncLogModel.started_at.desc()).limit(limit)
        )
        out: list[dict[str, Any]] = []
        for m in result.scalars().all():
            out.append(
                {
                    "id": m.id,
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

    # ---------- Служебные ----------

    async def _existing_ids(self, column, ids: list[Any]) -> set[Any]:
        existing: set[Any] = set()
        for chunk in _chunks(ids):
            result = await self._session.execute(select(column).where(column.in_(chunk)))
            existing.update(result.scalars().all())
        return existing

    async def clear_sheets_and_comments(self) -> None:
        """Удалить срез листов/замечаний (полная перезапись при импорте)."""
        await self._session.execute(delete(CdeCommentModel))
        await self._session.execute(delete(CdeSheetModel))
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
