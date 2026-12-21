"""SQLAlchemy-реализация LLMCallLogRepository (G-B02, FR-9/FR-24)."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.llm_call_log import LLMCallLogModel
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.ports.repositories import LLMCallLogRepository
from backend.src.domain.value_objects.enums import (
    LLMCallCostStatus,
    LLMCallStatus,
)


class SqlAlchemyLLMCallLogRepository(LLMCallLogRepository):
    """Append-only журнал вызовов LLM на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: LLMCallLog) -> LLMCallLog:
        model = self._to_model(entry)
        self._session.add(model)
        await self._session.flush()
        return self._to_domain(model)

    async def get_by_id(self, log_id: UUID) -> LLMCallLog | None:
        model = await self._session.get(LLMCallLogModel, log_id)
        return self._to_domain(model) if model is not None else None

    async def list_by_correlation(
        self, correlation_id: str, *, limit: int = 100
    ) -> list[LLMCallLog]:
        stmt = (
            select(LLMCallLogModel)
            .where(LLMCallLogModel.correlation_id == correlation_id)
            .order_by(LLMCallLogModel.created_at.asc(), LLMCallLogModel.id.asc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def list_by_project(
        self, project_id: UUID, *, limit: int = 100
    ) -> list[LLMCallLog]:
        stmt = (
            select(LLMCallLogModel)
            .where(LLMCallLogModel.project_id == project_id)
            .order_by(
                LLMCallLogModel.created_at.desc(), LLMCallLogModel.id.desc()
            )
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: LLMCallLogModel) -> LLMCallLog:
        return LLMCallLog(
            id=model.id,
            correlation_id=model.correlation_id,
            purpose=model.purpose,
            project_id=model.project_id,
            task_id=model.task_id,
            provider=model.provider,
            model=model.model,
            classification=model.classification,
            prompt_version=model.prompt_version,
            skill_version=model.skill_version,
            step=model.step,
            input_tokens=model.input_tokens,
            output_tokens=model.output_tokens,
            total_tokens=model.total_tokens,
            cost_est=(
                Decimal(model.cost_est) if model.cost_est is not None else None
            ),
            cost_status=LLMCallCostStatus(model.cost_status),
            latency_ms=model.latency_ms,
            status=LLMCallStatus(model.status),
            policy=model.policy,
            reason_code=model.reason_code,
            error_code=model.error_code,
            created_at=model.created_at,
        )

    @staticmethod
    def _to_model(entry: LLMCallLog) -> LLMCallLogModel:
        return LLMCallLogModel(
            id=entry.id,
            correlation_id=entry.correlation_id,
            purpose=entry.purpose,
            project_id=entry.project_id,
            task_id=entry.task_id,
            provider=entry.provider,
            model=entry.model,
            classification=entry.classification,
            prompt_version=entry.prompt_version,
            skill_version=entry.skill_version,
            step=entry.step,
            input_tokens=entry.input_tokens,
            output_tokens=entry.output_tokens,
            total_tokens=entry.total_tokens,
            cost_est=entry.cost_est,
            cost_status=entry.cost_status.value,
            latency_ms=entry.latency_ms,
            status=entry.status.value,
            policy=entry.policy,
            reason_code=entry.reason_code,
            error_code=entry.error_code,
        )
