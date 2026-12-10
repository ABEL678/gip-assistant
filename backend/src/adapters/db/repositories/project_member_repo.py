"""SQLAlchemy-реализация ProjectMemberRepository."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.project_member import ProjectMember as ProjectMemberModel
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.ports.repositories import ProjectMemberRepository
from backend.src.domain.value_objects.enums import ProjectMemberRole


class SqlAlchemyProjectMemberRepository(ProjectMemberRepository):
    """Репозиторий членства в проектах (таблица `project_members`)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, member_id: UUID) -> ProjectMember | None:
        stmt = select(ProjectMemberModel).where(ProjectMemberModel.id == member_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_id_and_project(
        self,
        member_id: UUID,
        project_id: UUID,
    ) -> ProjectMember | None:
        """Членство по id **и** проекту (аудит безопасности F-2).

        Условие `project_id` стоит в самом запросе, а не в вызывающем коде:
        иначе мутация по `member_id` из запроса адресовала бы объект чужого
        проекта. `None` возвращается и когда членства нет, и когда оно другого
        проекта — различение дало бы оракул существования (роуты отвечают 404).
        """
        stmt = select(ProjectMemberModel).where(
            ProjectMemberModel.id == member_id,
            ProjectMemberModel.project_id == project_id,
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_project(self, project_id: UUID) -> list[ProjectMember]:
        stmt = (
            select(ProjectMemberModel)
            .where(ProjectMemberModel.project_id == project_id)
            .order_by(ProjectMemberModel.created_at)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def get_by_project_and_user(
        self,
        project_id: UUID,
        user_id: UUID,
    ) -> ProjectMember | None:
        stmt = select(ProjectMemberModel).where(
            ProjectMemberModel.project_id == project_id,
            ProjectMemberModel.user_id == user_id,
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def save(self, member: ProjectMember) -> ProjectMember:
        model = self._to_model(member)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def upsert(self, member: ProjectMember) -> ProjectMember:
        """Идемпотентная вставка/смена роли членства (правило П-1).

        Ключ конфликта — бизнес-ключ `(project_id, user_id)`
        (`uq_project_members_project_user`), а не суррогатный `id`: повторный
        вызов с новым `id` не создаёт дубль и не падает от `IntegrityError`,
        а приводит роль к переданной. Частичный `uq_project_members_one_gip`
        остаётся последним рубежом правила «один ГИП на проект».
        """
        table = ProjectMemberModel.__table__
        stmt = (
            pg_insert(table)
            .values(
                id=member.id,
                project_id=member.project_id,
                user_id=member.user_id,
                role_in_project=member.role_in_project.value,
            )
            .on_conflict_do_update(
                index_elements=["project_id", "user_id"],
                set_={
                    "role_in_project": member.role_in_project.value,
                    # `onupdate` модели — ORM-уровень; core-запрос его не
                    # применяет, поэтому метку времени ставим явно.
                    "updated_at": func.now(),
                },
            )
            .returning(table)
        )
        result = await self._session.execute(stmt)
        row = result.one()
        await self._session.flush()
        return ProjectMember(
            id=row.id,
            project_id=row.project_id,
            user_id=row.user_id,
            role_in_project=ProjectMemberRole(row.role_in_project),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def delete(self, member_id: UUID) -> None:
        stmt = delete(ProjectMemberModel).where(ProjectMemberModel.id == member_id)
        await self._session.execute(stmt)
        await self._session.flush()

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ProjectMemberModel) -> ProjectMember:
        return ProjectMember(
            id=model.id,
            project_id=model.project_id,
            user_id=model.user_id,
            role_in_project=ProjectMemberRole(model.role_in_project),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ProjectMember) -> ProjectMemberModel:
        return ProjectMemberModel(
            id=domain.id,
            project_id=domain.project_id,
            user_id=domain.user_id,
            role_in_project=domain.role_in_project.value,
        )
