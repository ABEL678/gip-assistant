"""SQLAlchemy-реализация ExternalIdLinkRepository (шаг 5.1).

Идемпотентность реестра: повтор активной пары `(source, external_id)`
не создаёт дубль — возвращается существующая запись. `try/except
IntegrityError` стоит только на гонке (частичный UNIQUE `WHERE is_active`
на уровне БД), это не валидация.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.external_id_link import ExternalIdLinkModel
from backend.src.domain.entities.external_id_link import ExternalIdLink
from backend.src.domain.ports.repositories import ExternalIdLinkRepository
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
)


class SqlAlchemyExternalIdLinkRepository(ExternalIdLinkRepository):
    """Реестр external_id на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_none(
        self,
        source: ExternalIdSource,
        external_id: str,
    ) -> ExternalIdLink | None:
        stmt = select(ExternalIdLinkModel).where(
            ExternalIdLinkModel.source == source,
            ExternalIdLinkModel.external_id == external_id,
            ExternalIdLinkModel.is_active.is_(True),
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model is not None else None

    async def save(self, link: ExternalIdLink) -> ExternalIdLink:
        existing = await self.get_or_none(link.source, link.external_id)
        if existing is not None:
            # Активная пара уже зарегистрирована — игнор повтора.
            return existing

        try:
            # SAVEPOINT: при гонке откатывается только вставка,
            # внешняя транзакция остаётся рабочей.
            async with self._session.begin_nested():
                merged = await self._session.merge(self._to_model(link))
        except IntegrityError:
            # Гонка: параллельная вставка успела раньше (частичный UNIQUE).
            existing = await self.get_or_none(link.source, link.external_id)
            if existing is None:
                raise
            return existing

        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    async def list_by_object(
        self,
        object_type: ExternalIdObjectType,
        object_id: UUID,
    ) -> list[ExternalIdLink]:
        stmt = (
            select(ExternalIdLinkModel)
            .where(
                ExternalIdLinkModel.object_type == object_type,
                ExternalIdLinkModel.object_id == object_id,
            )
            .order_by(ExternalIdLinkModel.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ExternalIdLinkModel) -> ExternalIdLink:
        return ExternalIdLink(
            id=model.id,
            object_type=ExternalIdObjectType(model.object_type),
            object_id=model.object_id,
            source=ExternalIdSource(model.source),
            external_id=model.external_id,
            payload_version=model.payload_version,
            idempotency_key=model.idempotency_key,
            is_active=model.is_active,
            payload_hash=model.payload_hash,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ExternalIdLink) -> ExternalIdLinkModel:
        return ExternalIdLinkModel(
            id=domain.id,
            object_type=domain.object_type.value,
            object_id=domain.object_id,
            source=domain.source.value,
            external_id=domain.external_id,
            payload_version=domain.payload_version,
            idempotency_key=domain.idempotency_key,
            is_active=domain.is_active,
            payload_hash=domain.payload_hash,
        )
