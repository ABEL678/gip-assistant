"""SQLAlchemy-реализация ProjectMemberSectionRepository.

Связь участника с разделами — join-таблица `project_member_sections`
(подзадача R1.4, план §2.2). Insert идемпотентен: `ON CONFLICT DO NOTHING` по
`uq_project_member_sections_member_section`, поэтому повторная выдача
дисциплины не падает и не создаёт дубль даже при гонке (БД — последний рубеж
идемпотентности, как у `StageProgressRepository.add_if_absent`).
"""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.project_member_section import (
    ProjectMemberSection as ProjectMemberSectionModel,
)
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.ports.repositories import ProjectMemberSectionRepository


class SqlAlchemyProjectMemberSectionRepository(ProjectMemberSectionRepository):
    """Репозиторий дисциплин участника (таблица `project_member_sections`)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def link(
        self,
        project_id: UUID,
        member_id: UUID,
        section_id: UUID,
    ) -> bool:
        stmt = (
            pg_insert(ProjectMemberSectionModel)
            .values(
                project_id=project_id,
                project_member_id=member_id,
                project_section_id=section_id,
            )
            .on_conflict_do_nothing(
                constraint="uq_project_member_sections_member_section"
            )
            .returning(ProjectMemberSectionModel.id)
        )
        inserted = await self._session.scalar(stmt)
        await self._session.flush()
        return inserted is not None

    async def unlink(
        self,
        project_id: UUID,
        member_id: UUID,
        section_id: UUID,
    ) -> bool:
        stmt = (
            delete(ProjectMemberSectionModel)
            .where(
                ProjectMemberSectionModel.project_id == project_id,
                ProjectMemberSectionModel.project_member_id == member_id,
                ProjectMemberSectionModel.project_section_id == section_id,
            )
            .returning(ProjectMemberSectionModel.id)
        )
        deleted = await self._session.scalar(stmt)
        await self._session.flush()
        return deleted is not None

    async def list_sections(self, member_id: UUID) -> list[ProjectSection]:
        stmt = (
            select(ProjectSectionModel)
            .join(
                ProjectMemberSectionModel,
                ProjectMemberSectionModel.project_section_id
                == ProjectSectionModel.id,
            )
            .where(ProjectMemberSectionModel.project_member_id == member_id)
            .order_by(ProjectSectionModel.order, ProjectSectionModel.code)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def list_member_ids(
        self,
        project_id: UUID,
        section_id: UUID,
    ) -> list[UUID]:
        stmt = (
            select(ProjectMemberSectionModel.project_member_id)
            .where(
                ProjectMemberSectionModel.project_id == project_id,
                ProjectMemberSectionModel.project_section_id == section_id,
            )
            .order_by(ProjectMemberSectionModel.created_at)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_sections(self, member_id: UUID) -> int:
        """Сколько дисциплин закреплено за участником (для предупреждений)."""
        stmt = (
            select(func.count())
            .select_from(ProjectMemberSectionModel)
            .where(ProjectMemberSectionModel.project_member_id == member_id)
        )
        return int(await self._session.scalar(stmt) or 0)

    @staticmethod
    def _to_domain(model: ProjectSectionModel) -> ProjectSection:
        return ProjectSection(
            id=model.id,
            project_id=model.project_id,
            code=model.code,
            name=model.name,
            order=model.order,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
