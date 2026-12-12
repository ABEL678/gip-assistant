"""SQLAlchemy-реализация ImportLogRepository."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.import_log import ImportLog as ImportLogModel
from backend.src.domain.entities.import_log import ImportLog
from backend.src.domain.ports.repositories import ImportLogRepository
from backend.src.domain.value_objects.enums import (
    ImportStatus,
    status_for_write,
    status_from_db,
)

logger = logging.getLogger(__name__)


class SqlAlchemyImportLogRepository(ImportLogRepository):
    """Репозиторий логов импорта Excel."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, log_id: UUID) -> ImportLog | None:
        stmt = select(ImportLogModel).where(ImportLogModel.id == log_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_project(self, project_id: UUID) -> list[ImportLog]:
        stmt = (
            select(ImportLogModel)
            .where(ImportLogModel.project_id == project_id)
            .order_by(ImportLogModel.imported_at.desc())
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def get_pending(self) -> ImportLog | None:
        """Взять первый лог со статусом 'parsing' (для воркера)."""
        stmt = (
            select(ImportLogModel)
            .where(ImportLogModel.status == ImportStatus.PARTIAL)
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def save(self, log: ImportLog) -> ImportLog:
        model = self._to_model(log)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ImportLogModel) -> ImportLog:
        """Строка `import_logs` → домен; статус читается терпимо (M-3)."""
        status, status_raw = status_from_db(
            ImportStatus,
            model.status,
            field="import_logs.status",
            object_label=f"лог импорта {model.id}",
        )
        if status_raw is not None:
            logger.warning(
                "дефект данных: лог импорта %s — статус %r не входит в "
                "перечень; строка помечена как «статус неизвестен»",
                model.id,
                status_raw,
            )
        return ImportLog(
            id=model.id,
            project_id=model.project_id,
            filename=model.filename,
            rows_imported=model.rows_imported,
            rows_failed=model.rows_failed,
            status=status,
            status_raw=status_raw,
            column_mapping=model.column_mapping,
            error_details=model.error_details,
            imported_at=model.imported_at,
        )

    @staticmethod
    def _to_model(domain: ImportLog) -> ImportLogModel:
        return ImportLogModel(
            id=domain.id,
            project_id=domain.project_id,
            filename=domain.filename,
            rows_imported=domain.rows_imported,
            rows_failed=domain.rows_failed,
            # Строка с нераспознанным статусом не записывается (M-3).
            status=status_for_write(
                ImportStatus,
                domain.status,
                domain.status_raw,
                field="import_logs.status",
                object_label=f"лог импорта {domain.id}",
            ),
            column_mapping=domain.column_mapping,
            error_details=domain.error_details,
        )
