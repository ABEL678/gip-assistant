"""SQLAlchemy-реализация ProjectRepository."""

import logging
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
    ObjectTypeSource,
    StageType,
    UnknownStageError,
    safe_stage_code,
    stage_from_db,
)

logger = logging.getLogger(__name__)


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

    async def get_id_by_code(self, code: str) -> UUID | None:
        """id проекта по коду без чтения стадии (гейт доступа, S-3)."""
        stmt = select(ProjectModel.id).where(ProjectModel.code == code)
        result = await self._session.execute(stmt)
        return result.scalars().first()

    async def get_all(self, limit: int = 100, offset: int = 0) -> list[Project]:
        """Все проекты; стадия читается терпимо (S-1, аудит Г12).

        Одна испорченная строка `projects.stage` не роняет список: строка
        приходит с `stage=None` и фактическим кодом в `stage_raw`. Скрывать
        её нельзя — иначе дефект данных нечем найти.
        """
        stmt = (
            select(ProjectModel)
            .order_by(ProjectModel.created_at)
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [
            self._to_domain(m, tolerant_stage=True)
            for m in result.scalars().all()
        ]

    async def get_by_member(
        self, user_id: UUID, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        """Проекты пользователя по членству (R2.3), а не по владельцу.

        `UNIQUE(project_id, user_id)` в `project_members` не даёт дублей,
        поэтому `DISTINCT` не нужен: одна строка членства — один проект.
        Стадия читается терпимо — как в `get_all` (S-1).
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
        return [
            self._to_domain(m, tolerant_stage=True)
            for m in result.scalars().all()
        ]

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
    def _to_domain(model: ProjectModel, *, tolerant_stage: bool = False) -> Project:
        """Строка БД → домен; стадия — строго или терпимо.

        Терпимый режим (`tolerant_stage=True`) — только для агрегирующего
        чтения (`get_all`/`get_by_member`): неизвестная стадия не роняет весь
        список, строка помечается `stage=None` + `stage_raw`. Карточка
        (`get_by_id`/`get_by_code`) остаётся строгой: у неё доменный `409`
        (`UnknownStageError`) — это и есть внятный отказ.

        Args:
            model: Строка `projects`.
            tolerant_stage: Не бросать на неизвестной стадии (список).

        Returns:
            Доменную сущность проекта.

        Raises:
            UnknownStageError: стадия не из перечня и режим строгий.
        """
        stage: StageType | None
        stage_raw: str | None = None
        try:
            stage = stage_from_db(
                model.stage, object_label=f"проект {model.id}"
            )
        except UnknownStageError as err:
            if not tolerant_stage:
                raise
            logger.warning(
                "дефект данных: список проектов, строка %s — %r; "
                "строка помечена как «стадия неизвестна»",
                model.id,
                err.value,
            )
            stage, stage_raw = None, safe_stage_code(err.value) or None
        return Project(
            id=model.id,
            name=model.name,
            code=model.code,
            stage=stage,
            stage_raw=stage_raw,
            object_type=(
                ObjectType(model.object_type) if model.object_type else None
            ),
            object_type_source=(
                ObjectTypeSource(model.object_type_source)
                if model.object_type_source
                else None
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
        if domain.stage is None:
            # Строка, чья стадия не читается, — только для чтения: запись
            # `None` упёрлась бы в `NOT NULL`, а подстановка `PD` была бы
            # подменой управленческого значения (Д2). Ремонт такой строки —
            # вне приложения (аудит Г12, S-1).
            raise ValueError(
                "нельзя сохранить проект с неизвестной стадией: "
                f"{domain.id} требует ручной правки строки в БД"
            )
        return ProjectModel(
            id=domain.id,
            name=domain.name,
            code=domain.code,
            stage=domain.stage,
            object_type=(
                domain.object_type.value if domain.object_type else None
            ),
            object_type_source=(
                domain.object_type_source.value
                if domain.object_type_source
                else None
            ),
            client=domain.client,
            contract_number=domain.contract_number,
            owner_user_id=domain.owner_user_id,
            organization_id=domain.organization_id,
            data_security_level=domain.data_security_level.value,
        )
