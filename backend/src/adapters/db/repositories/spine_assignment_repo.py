"""SQLAlchemy-реализация SpineAssignmentRepository (пакет Г11, §3.7).

Хранит замороженный факт задания: момент решения и тело сообщения пишутся
один раз, повтор берёт их оттуда, поэтому `payload_hash` при повторе совпадает
с прежним и СОД отвечает `200 duplicate`, а не `409` (аудит Г11, B1).
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.spine_assignment import SpineAssignmentModel
from backend.src.domain.entities.spine_assignment import AssignmentFact
from backend.src.domain.ports.repositories import SpineAssignmentRepository
from backend.src.domain.value_objects.spine_assignment import AssignmentKind


class SqlAlchemySpineAssignmentRepository(SpineAssignmentRepository):
    """Факты заданий сверху на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, external_id: str) -> AssignmentFact | None:
        stmt = select(SpineAssignmentModel).where(
            SpineAssignmentModel.external_id == external_id
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    async def save(self, fact: AssignmentFact) -> AssignmentFact:
        """Создать или обновить факт (merge по `id`).

        Задание создаётся один раз: `merged` перезаписывает `payload` только
        тем же телом, которое уже лежит в записи (сервис берёт его оттуда).
        """
        model = self._to_model(fact)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: SpineAssignmentModel) -> AssignmentFact:
        return AssignmentFact(
            id=model.id,
            external_id=model.external_id,
            project_code=model.project_code,
            kind=AssignmentKind(model.kind),
            value=model.value,
            name=model.name,
            reason=model.reason,
            assigned_at=model.assigned_at,
            payload=dict(model.payload or {}),
            payload_version=model.payload_version,
            outcome=model.outcome,
            http_status=model.http_status,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: AssignmentFact) -> SpineAssignmentModel:
        return SpineAssignmentModel(
            id=domain.id,
            external_id=domain.external_id,
            project_code=domain.project_code,
            kind=domain.kind,
            value=domain.value,
            name=domain.name,
            reason=domain.reason,
            assigned_at=domain.assigned_at,
            payload=dict(domain.payload or {}),
            payload_version=domain.payload_version,
            outcome=domain.outcome,
            http_status=domain.http_status,
        )
