"""SQLAlchemy-реализация ProjectRepository."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.repositories import ProjectRepository
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ObjectType,
    stage_from_db,
)


class SqlAlchemyProjectRepository(ProjectRepository):
    """Репозиторий проектов на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, project_id: UUID) -> Project | None:
        stmt = select(ProjectModel).where(ProjectModel.id == project_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_code(self, code: str) -> Project | None:
        stmt = select(ProjectModel).where(ProjectModel.code == code)
        result = await self._session.execute(stmt)
        model = result.scalars().first()
        return self._to_domain(model) if model else None

    async def get_all(self, limit: int = 100, offset: int = 0) -> list[Project]:
        stmt = (
            select(ProjectModel)
            .order_by(ProjectModel.created_at)
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def get_by_member(
        self, user_id: UUID, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        """Проекты пользователя по членству (R2.3), а не по владельцу.

        `UNIQUE(project_id, user_id)` в `project_members` не даёт дублей,
        поэтому `DISTINCT` не нужен: одна строка членства — один проект.
        """
        stmt = (
            select(ProjectModel)
            .join(
                ProjectMemberModel,
                ProjectMemberModel.project_id == ProjectModel.id,
            )
            .where(ProjectMemberModel.user_id == user_id)
            .order_by(ProjectModel.created_at)
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def save(self, project: Project) -> Project:
        model = self._to_model(project)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def delete(self, project_id: UUID) -> None:
        stmt = delete(ProjectModel).where(ProjectModel.id == project_id)
        await self._session.execute(stmt)
        await self._session.flush()

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ProjectModel) -> Project:
        return Project(
            id=model.id,
            name=model.name,
            code=model.code,
            # Терпимое чтение (Д2): строка стадии в БД может содержать
            # значение, которого домен не знает (бэкап, ручная правка).
            # Молчаливая строка вместо `StageType` давала бы `500` уже на
            # сериализации ответа — отказываем явно и с объектом.
            stage=stage_from_db(model.stage, object_label=f"проект {model.id}"),
            object_type=(
                ObjectType(model.object_type) if model.object_type else None
            ),
            client=model.client,
            contract_number=model.contract_number,
            owner_user_id=model.owner_user_id,
            organization_id=model.organization_id,
            data_security_level=DataSecurityLevel(model.data_security_level),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: Project) -> ProjectModel:
        return ProjectModel(
            id=domain.id,
            name=domain.name,
            code=domain.code,
            stage=domain.stage,
            object_type=(
                domain.object_type.value if domain.object_type else None
            ),
            client=domain.client,
            contract_number=domain.contract_number,
            owner_user_id=domain.owner_user_id,
            organization_id=domain.organization_id,
            data_security_level=domain.data_security_level.value,
        )
