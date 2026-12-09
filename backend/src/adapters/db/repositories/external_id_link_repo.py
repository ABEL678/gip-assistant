"""SQLAlchemy-реализация ExternalIdLinkRepository (шаг 5.1).

Семантика идемпотентности (шаг 5.1, follow-up аудита; долги закрыты в 5.2):

- активная пара `(source, external_id)` сверяется с `idempotency_key`
  (`external_id + payload_version`, §0.3 п. 3 МАСТЕР-СПЕКИ 8.0),
  `(object_type, object_id)` и `payload_hash` (sha256 тела);
- полное совпадение — идемпотентный повтор, возвращается существующая запись;
- расхождение — доменная `ExternalIdLinkConflictError`: старую ссылку нужно
  явно деактивировать (`deactivate`) или заменить (`supersede`). Supersede
  допустим только для нового payload того же `object_id`.

`try/except IntegrityError` стоит только на гонке вставки (частичный UNIQUE
`WHERE is_active` на уровне БД), это не валидация.
"""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.external_id_link import ExternalIdLinkModel
from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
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
            if self._is_same_link(existing, link):
                # Идемпотентный повтор: та же версия payload, тот же объект.
                return existing
            raise ExternalIdLinkConflictError(
                "активная пара (source, external_id) связана с другой версией "
                "payload или другим объектом — требуется явная деактивация "
                "(supersede)"
            )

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

    async def deactivate(self, link_id: UUID) -> bool:
        """Снять `is_active` со ссылки: строка остаётся историей (supersede).

        Returns:
            `True` — строка найдена и деактивирована, `False` — строки нет.
        """
        result = await self._session.execute(
            update(ExternalIdLinkModel)
            .where(ExternalIdLinkModel.id == link_id)
            .values(is_active=False)
        )
        await self._session.flush()
        return bool(result.rowcount)

    async def supersede(self, link: ExternalIdLink) -> ExternalIdLink:
        """Явно заменить активную ссылку новой версией (деактивация + save).

        Supersede допустим только для новой версии payload **того же объекта**:
        переназначение `external_id` другому `object_id` молча запрещено
        (сначала `deactivate`, затем осознанная регистрация).
        """
        existing = await self.get_or_none(link.source, link.external_id)
        if existing is not None:
            if existing.object_id != link.object_id:
                raise ExternalIdLinkConflictError(
                    "external_id закреплён за другим объектом: supersede "
                    "допустим только для новой версии payload того же объекта"
                )
            if not self._is_same_link(existing, link):
                await self.deactivate(existing.id)
        return await self.save(link)

    @staticmethod
    def _is_same_link(existing: ExternalIdLink, incoming: ExternalIdLink) -> bool:
        """Идемпотентный повтор: та же версия payload, hash и тот же объект."""
        return (
            existing.idempotency_key == incoming.idempotency_key
            and existing.object_type == incoming.object_type
            and existing.object_id == incoming.object_id
            and existing.payload_hash == incoming.payload_hash
        )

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

    async def list_active_by_objects(
        self,
        object_type: ExternalIdObjectType,
        object_ids: list[UUID],
    ) -> list[ExternalIdLink]:
        """Активные ссылки батчем (без N+1); пустой список → без запроса."""
        if not object_ids:
            return []
        stmt = (
            select(ExternalIdLinkModel)
            .where(
                ExternalIdLinkModel.object_type == object_type,
                ExternalIdLinkModel.object_id.in_(object_ids),
                ExternalIdLinkModel.is_active.is_(True),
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
            object_type=model.object_type,
            object_id=model.object_id,
            source=model.source,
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
            object_type=domain.object_type,
            object_id=domain.object_id,
            source=domain.source,
            external_id=domain.external_id,
            payload_version=domain.payload_version,
            idempotency_key=domain.idempotency_key,
            is_active=domain.is_active,
            payload_hash=domain.payload_hash,
        )
