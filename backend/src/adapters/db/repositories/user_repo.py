"""SQLAlchemy-реализация UserRepository."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.user import User as UserModel
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import UserRepository
from backend.src.domain.value_objects.enums import UserRole

logger = logging.getLogger(__name__)

#: Роль для неизвестного значения в БД. `OBSERVER` — наименьшие права:
#: порча строки даёт отказ в правах (fail-closed), а не повышение.
_FALLBACK_ROLE = UserRole.OBSERVER


def _normalize_role(value: object) -> UserRole:
    """Привести роль из БД к доменному `UserRole`.

    Колонка `users.role` — `Mapped[str]`/`String(20)` с CHECK'ом допустимых
    значений, поэтому драйвер отдаёт строку (`"OBSERVER"`), а домен ждёт
    enum. Приведение живёт здесь, на границе адаптера: иначе отказ гейта
    падал в `AttributeError` на `role.value` и отдавал 500 вместо 403 на
    всех отказах `ROLE_GUARD` (аудит R3.1, F1).

    Неизвестное значение (CHECK в БД его не пускает, но внешняя запись или
    строка из прошлой схемы — может) не бросает исключение: `ValueError` на
    чтении пользователя превратил бы порчу одной строки в 500 на всех его
    запросах. Вместо этого — `OBSERVER` (наименьшие права) и `warning`,
    чтобы расхождение было видно в логах, а не молчало.
    """
    if isinstance(value, UserRole):
        return value
    if isinstance(value, str):
        try:
            return UserRole(value)
        except ValueError:
            pass
    logger.warning(
        "Неизвестная роль в users.role: %r — применяю %s",
        value,
        _FALLBACK_ROLE.value,
    )
    return _FALLBACK_ROLE


class SqlAlchemyUserRepository(UserRepository):
    """Репозиторий пользователей."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: UUID) -> User | None:
        stmt = select(UserModel).where(UserModel.id == user_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        stmt = select(UserModel).where(UserModel.telegram_id == telegram_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(UserModel).where(UserModel.email == email)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def get_all_with_telegram(self) -> list[User]:
        stmt = select(UserModel).where(
            UserModel.is_active.is_(True),
            UserModel.telegram_id.is_not(None),
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def save(self, user: User) -> User:
        model = self._to_model(user)
        if user.password_hash is None:
            # merge() записал бы NULL поверх существующего хэша: доменный User
            # приходит без password_hash (поле не читается наружу). Сохраняем
            # прежний хэш, если он был в БД.
            existing = await self._session.get(UserModel, user.id)
            if existing is not None and existing.password_hash is not None:
                model.password_hash = existing.password_hash
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: UserModel) -> User:
        return User(
            id=model.id,
            name=model.name,
            # Единственная точка приведения: все чтения идут через `_to_domain`.
            role=_normalize_role(model.role),
            email=model.email,
            telegram_id=model.telegram_id,
            is_active=model.is_active,
            is_admin=model.is_admin,
            organization_id=model.organization_id,
            created_at=model.created_at,
            password_hash=model.password_hash,
            email_verified_at=model.email_verified_at,
        )

    @staticmethod
    def _to_model(domain: User) -> UserModel:
        return UserModel(
            id=domain.id,
            name=domain.name,
            role=domain.role,
            email=domain.email,
            telegram_id=domain.telegram_id,
            is_active=domain.is_active,
            is_admin=domain.is_admin,
            organization_id=domain.organization_id,
            password_hash=domain.password_hash,
            email_verified_at=domain.email_verified_at,
        )
