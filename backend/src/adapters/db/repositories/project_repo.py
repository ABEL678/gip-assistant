"""SQLAlchemy-реализация ProjectRepository."""

import logging
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.domain.entities.project import (
    DuplicateProjectCodeError,
    Project,
    ProjectCodeAlreadyExistsError,
)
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
        """Проект по коду — адресу спайновских pull-маршрутов.

        Дублей кода быть не должно (`uq_projects_code`, миграция
        `a4d5e6f7b8c9`), но если они есть на старых данных, читается вторая
        строка и поднимается `DuplicateProjectCodeError` — тихий `.first()`
        проверил бы членство не в том проекте, который назван адресом
        (аудит 15.12.2026, MAJOR-4).
        """
        stmt = select(ProjectModel).where(ProjectModel.code == code).limit(2)
        result = await self._session.execute(stmt)
        models = result.scalars().all()
        if len(models) > 1:
            logger.error(
                "projects.code не уникален: code=%s, строк=%d — адрес "
                "двусмыслен, отказ вместо выбора первой",
                code,
                len(models),
            )
            raise DuplicateProjectCodeError(code)
        return self._to_domain(models[0]) if models else None

    async def get_id_by_code(self, code: str) -> UUID | None:
        """id проекта по коду без чтения стадии (гейт доступа, S-3).

        Та же строгость, что у `get_by_code`: несколько строк на код —
        явный отказ (`DuplicateProjectCodeError`), а не произвольная строка.
        """
        stmt = select(ProjectModel.id).where(ProjectModel.code == code).limit(2)
        result = await self._session.execute(stmt)
        ids = result.scalars().all()
        if len(ids) > 1:
            logger.error(
                "projects.code не уникален: code=%s, строк=%d — id проекта "
                "не определён",
                code,
                len(ids),
            )
            raise DuplicateProjectCodeError(code)
        return ids[0] if ids else None

    async def get_organization_id(self, project_id: UUID) -> UUID | None:
        """Организация проекта без декодирования стадии (G-B07).

        Гейт доступа решает вопрос по организации и членству ещё до того, как
        строка проекта станет доменным объектом (`raise_unreadable_stage`).
        `None` — строки нет либо `organization_id` не задан.
        """
        stmt = select(ProjectModel.organization_id).where(
            ProjectModel.id == project_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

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
        """Проекты пользователя по членству и организации (R2.3, G-B07).

        `UNIQUE(project_id, user_id)` в `project_members` не даёт дублей,
        поэтому `DISTINCT` не нужен: одна строка членства — один проект.
        Организация берётся из строки пользователя (`users.organization_id`)
        и обязана совпадать с организацией проекта; `NULL` у любой стороны —
        строка не возвращается (fail-closed, а не «все компании»).
        Стадия читается терпимо — как в `get_all` (S-1).
        """
        stmt = (
            select(ProjectModel)
            .join(
                ProjectMemberModel,
                ProjectMemberModel.project_id == ProjectModel.id,
            )
            .join(
                UserModel,
                UserModel.id == ProjectMemberModel.user_id,
            )
            .where(
                ProjectMemberModel.user_id == user_id,
                UserModel.organization_id.is_not(None),
                ProjectModel.organization_id == UserModel.organization_id,
            )
            .order_by(ProjectModel.created_at)
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [
            self._to_domain(m, tolerant_stage=True)
            for m in result.scalars().all()
        ]

    async def get_by_organization(
        self, organization_id: UUID | None, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        """Проекты организации — область `ORG_HEAD` (G-B07).

        `organization_id = NULL` не означает «все проекты»: пустой список
        (fail-closed). Стадия читается терпимо — как в `get_all` (S-1).
        """
        if organization_id is None:
            return []
        stmt = (
            select(ProjectModel)
            .where(ProjectModel.organization_id == organization_id)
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
        """Сохранить проект; занятый код — доменный отказ, а не `500`.

        `uq_projects_code` (миграция `a4d5e6f7b8c9`) — последний рубеж
        уникальности кода: `ProjectService.create_project` проверяет код до
        записи, но между проверкой и `flush` строку мог создать другой запрос.
        Тогда `IntegrityError` превращается в `ProjectCodeAlreadyExistsError`
        (роут отдаёт `409`), а не в необъяснимую ошибку сервера.
        """
        model = self._to_model(project)
        try:
            merged = await self._session.merge(model)
            await self._session.flush()
        except IntegrityError as err:
            if "uq_projects_code" in str(err.orig):
                logger.warning(
                    "код проекта занят: code=%s (uq_projects_code)",
                    project.code,
                )
                raise ProjectCodeAlreadyExistsError(project.code) from err
            raise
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
            data_security_level=(
                DataSecurityLevel(model.data_security_level)
                if model.data_security_level is not None
                else None
            ),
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
            data_security_level=(
                domain.data_security_level.value
                if domain.data_security_level is not None
                else None
            ),
        )
