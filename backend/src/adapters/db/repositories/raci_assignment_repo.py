"""SQLAlchemy-реализация RaciAssignmentRepository (таблица `raci_assignments`).

Шаг 1.1 плана методик. `save` — `session.merge()` по id (правило проекта:
create + update одним методом). `replace_for_object` удаляет прежние роли
объекта и вставляет новый набор в той же транзакции запроса: частично
применённого набора не бывает, а коммит делает `get_db_session`.
"""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.raci_assignment import RaciAssignmentModel
from backend.src.domain.entities.raci_assignment import RaciAssignment
from backend.src.domain.ports.repositories import RaciAssignmentRepository
from backend.src.domain.value_objects.enums import RaciObjectType, RaciRole


class SqlAlchemyRaciAssignmentRepository(RaciAssignmentRepository):
    """RACI-роли A/C/I на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_object(
        self,
        object_type: RaciObjectType,
        object_id: UUID,
    ) -> list[RaciAssignment]:
        stmt = (
            select(RaciAssignmentModel)
            .where(
                RaciAssignmentModel.object_type == object_type,
                RaciAssignmentModel.object_id == object_id,
            )
            .order_by(
                RaciAssignmentModel.role,
                RaciAssignmentModel.user_id,
                RaciAssignmentModel.section_code,
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def list_by_project(self, project_id: UUID) -> list[RaciAssignment]:
        stmt = (
            select(RaciAssignmentModel)
            .where(RaciAssignmentModel.project_id == project_id)
            .order_by(
                RaciAssignmentModel.object_type,
                RaciAssignmentModel.object_id,
                RaciAssignmentModel.role,
            )
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(model) for model in result.scalars().all()]

    async def replace_for_object(
        self,
        object_type: RaciObjectType,
        object_id: UUID,
        assignments: list[RaciAssignment],
    ) -> list[RaciAssignment]:
        await self._session.execute(
            delete(RaciAssignmentModel).where(
                RaciAssignmentModel.object_type == object_type,
                RaciAssignmentModel.object_id == object_id,
            )
        )
        for assignment in assignments:
            self._session.add(self._to_model(assignment))
        await self._session.flush()
        return await self.list_for_object(object_type, object_id)

    async def save(self, assignment: RaciAssignment) -> RaciAssignment:
        model = await self._session.merge(self._to_model(assignment))
        await self._session.flush()
        return self._to_domain(model)

    # ---------- Mapping ----------

    @staticmethod
    def _to_model(assignment: RaciAssignment) -> RaciAssignmentModel:
        return RaciAssignmentModel(
            id=assignment.id,
            project_id=assignment.project_id,
            object_type=assignment.object_type,
            object_id=assignment.object_id,
            role=assignment.role,
            user_id=assignment.user_id,
            section_code=assignment.section_code,
        )

    @staticmethod
    def _to_domain(model: RaciAssignmentModel) -> RaciAssignment:
        return RaciAssignment(
            id=model.id,
            project_id=model.project_id,
            object_type=RaciObjectType(model.object_type),
            object_id=model.object_id,
            role=RaciRole(model.role),
            user_id=model.user_id,
            section_code=model.section_code,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
