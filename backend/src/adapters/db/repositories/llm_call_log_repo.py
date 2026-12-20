"""SQLAlchemy-реализация журнала вызовов LLM (T16).

`SqlAlchemyLLMCallLogRepository` — чтение/append в сессии вызывающего;
`SqlAlchemyLLMCallLogRecorder` — приёмник записи собственной короткоживущей
сессией (прецедент — `SqlAlchemyEmailVerificationRepository.register_failed_attempt`,
аудит B-1).
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.src.adapters.db.models.llm_call_log import LLMCallLogModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.ports.llm_call_log import (
    LLMCallLogRecorder,
    LLMCallLogRepository,
)
from backend.src.domain.value_objects.enums import LLMCallOutcome


class SqlAlchemyLLMCallLogRepository(LLMCallLogRepository):
    """Журнал вызовов LLM на SQLAlchemy (append-only, metadata-only)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, entry: LLMCallLog) -> LLMCallLog:
        model = self._to_model(entry)
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)
        return self._to_domain(model)

    async def list_page(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[LLMCallLog]:
        stmt = select(LLMCallLogModel)
        stmt = self._apply_filters(stmt, project_id=project_id, outcome=outcome)
        stmt = (
            stmt.order_by(
                LLMCallLogModel.created_at.desc(),
                LLMCallLogModel.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def count(
        self,
        *,
        project_id: UUID | None = None,
        outcome: LLMCallOutcome | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(LLMCallLogModel)
        stmt = self._apply_filters(stmt, project_id=project_id, outcome=outcome)
        return int(await self._session.scalar(stmt) or 0)

    @staticmethod
    def _apply_filters(stmt, *, project_id: UUID | None, outcome: LLMCallOutcome | None):
        if project_id is not None:
            stmt = stmt.where(LLMCallLogModel.project_id == project_id)
        if outcome is not None:
            stmt = stmt.where(LLMCallLogModel.outcome == outcome)
        return stmt

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: LLMCallLogModel) -> LLMCallLog:
        return LLMCallLog(
            id=model.id,
            project_id=model.project_id,
            provider=model.provider,
            model_name=model.model_name,
            sensitivity=model.sensitivity,
            outcome=model.outcome,
            reason=model.reason,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: LLMCallLog) -> LLMCallLogModel:
        return LLMCallLogModel(
            id=domain.id,
            project_id=domain.project_id,
            provider=domain.provider,
            model_name=domain.model_name,
            sensitivity=domain.sensitivity,
            outcome=domain.outcome,
            reason=domain.reason,
        )


class SqlAlchemyLLMCallLogRecorder(LLMCallLogRecorder):
    """Пишет строку журнала собственной короткоживущей сессией и коммитит её.

    Почему своя сессия: отказ/ошибка LLM завершается исключением, а
    `get_db_session` на исключении делает rollback транзакции запроса —
    строка журнала в сессии запроса была бы потеряна (тот же довод и тот же
    приём, что у `SqlAlchemyEmailVerificationRepository.register_failed_attempt`,
    аудит B-1: `counter_session_factory` + commit своей сессии).
    """

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] | None = None
    ) -> None:
        self._sessions = session_factory or AsyncSessionLocal

    async def record(self, entry: LLMCallLog) -> None:
        async with self._sessions() as session:
            await SqlAlchemyLLMCallLogRepository(session).append(entry)
            await session.commit()
