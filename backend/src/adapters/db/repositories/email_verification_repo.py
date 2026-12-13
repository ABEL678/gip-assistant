"""SQLAlchemy-реализация EmailVerificationRepository (задача 6.1a)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.src.adapters.db.models.email_verification_token import (
    EmailVerificationTokenModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.user_repo import SqlAlchemyUserRepository
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.email_verification_token import (
    EmailVerificationToken,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import EmailVerificationRepository


class SqlAlchemyEmailVerificationRepository(EmailVerificationRepository):
    """Токены подтверждения email и факт подтверждения в `users`.

    Счётчик неудачных попыток — исключение из общего правила «одна сессия на
    запрос»: он пишется **своей** транзакцией (`counter_session_factory`),
    потому что неверный код приводит к `HTTPException`, а `get_db_session`
    на исключении делает `rollback` (аудит B-1: инкремент в общей транзакции
    смывался, и лимит попыток не исполнялся). См. `register_failed_attempt`.
    """

    def __init__(
        self,
        session: AsyncSession,
        counter_session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._session = session
        self._users = SqlAlchemyUserRepository(session)
        self._counter_sessions = counter_session_factory or AsyncSessionLocal

    async def create(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> None:
        self._session.add(
            EmailVerificationTokenModel(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
            )
        )
        await self._session.flush()

    async def get_pending_for_user(
        self, user_id: UUID
    ) -> EmailVerificationToken | None:
        """Самая свежая непогашенная выдача (поиск для подтверждения по коду)."""
        stmt = (
            select(EmailVerificationTokenModel)
            .where(
                EmailVerificationTokenModel.user_id == user_id,
                EmailVerificationTokenModel.used_at.is_(None),
            )
            .order_by(EmailVerificationTokenModel.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        return EmailVerificationToken(
            id=model.id,
            user_id=model.user_id,
            token_hash=model.token_hash,
            expires_at=model.expires_at,
            used_at=model.used_at,
            attempts=model.attempts,
        )

    async def register_failed_attempt(
        self, token_hash: str, now: datetime, max_attempts: int
    ) -> int:
        """Инкремент попыток одним UPDATE; на лимите — гашение кода.

        Проверки и запись идут в одном операторе: два параллельных неверных
        ввода не могут оба увидеть «осталась одна попытка» и обнулить счётчик,
        а достижение лимита сразу гасит запись (`used_at`), поэтому
        исчерпанный код не примет уже никакой ввод.

        Запись выполняется **отдельной транзакцией** (`counter_session_factory`),
        а не в сессии запроса: неверный код всегда завершается доменной ошибкой,
        `get_db_session` откатывает транзакцию запроса, и инкремент в ней
        смывался бы — лимит попыток не исполнялся бы вовсе (аудит B-1).
        Отдельное соединение берёт только этот ряд: блокировки, которые держит
        транзакция запроса, ему не мешают (чтение выдачи идёт без `FOR UPDATE`),
        а зафиксированный счётчик виден следующим попыткам в READ COMMITTED.
        """
        attempts_col = EmailVerificationTokenModel.attempts
        stmt = (
            update(EmailVerificationTokenModel)
            .where(
                EmailVerificationTokenModel.token_hash == token_hash,
                EmailVerificationTokenModel.used_at.is_(None),
            )
            .values(
                attempts=attempts_col + 1,
                used_at=case(
                    (attempts_col + 1 >= max_attempts, now),
                    else_=EmailVerificationTokenModel.used_at,
                ),
            )
            .returning(EmailVerificationTokenModel.attempts)
        )
        async with self._counter_sessions() as counter_session:
            result = await counter_session.execute(stmt)
            row = result.first()
            attempts = int(row[0]) if row is not None else max_attempts
            await counter_session.commit()
        return attempts

    async def consume(self, token_hash: str, now: datetime) -> UUID | None:
        """Погасить токен одним UPDATE: проверки идут в предикате `WHERE`."""
        stmt = (
            update(EmailVerificationTokenModel)
            .where(
                EmailVerificationTokenModel.token_hash == token_hash,
                EmailVerificationTokenModel.used_at.is_(None),
                EmailVerificationTokenModel.expires_at > now,
            )
            .values(used_at=now)
            .returning(EmailVerificationTokenModel.user_id)
        )
        result = await self._session.execute(stmt)
        row = result.first()
        return row[0] if row is not None else None

    async def invalidate_pending(
        self, user_id: UUID, now: datetime, keep_token_hash: str | None = None
    ) -> int:
        conditions = [
            EmailVerificationTokenModel.user_id == user_id,
            EmailVerificationTokenModel.used_at.is_(None),
        ]
        if keep_token_hash is not None:
            # Только что отправленная ссылка должна остаться живой (аудит M2).
            conditions.append(
                EmailVerificationTokenModel.token_hash != keep_token_hash
            )
        stmt = (
            update(EmailVerificationTokenModel)
            .where(*conditions)
            .values(used_at=now)
        )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

    async def invalidate(self, token_hash: str, now: datetime) -> None:
        """Компенсация неудачной отправки: гасим ровно один токен."""
        stmt = (
            update(EmailVerificationTokenModel)
            .where(
                EmailVerificationTokenModel.token_hash == token_hash,
                EmailVerificationTokenModel.used_at.is_(None),
            )
            .values(used_at=now)
        )
        await self._session.execute(stmt)

    async def last_pending_issued_at(self, user_id: UUID) -> datetime | None:
        """`max(created_at)` по непогашенным токенам (основание кулдауна)."""
        stmt = select(func.max(EmailVerificationTokenModel.created_at)).where(
            EmailVerificationTokenModel.user_id == user_id,
            EmailVerificationTokenModel.used_at.is_(None),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def purge_expired(self, cutoff: datetime) -> int:
        """Удалить строки, протухшие раньше `cutoff` (уборка мусора, S6).

        Живые токены не задеваются: предикат только по `expires_at`.
        """
        stmt = delete(EmailVerificationTokenModel).where(
            EmailVerificationTokenModel.expires_at < cutoff
        )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

    async def mark_user_verified(
        self, user_id: UUID, now: datetime
    ) -> User | None:
        """Выставить факт подтверждения; уже подтверждённый — пропустить."""
        stmt = (
            update(UserModel)
            .where(
                UserModel.id == user_id,
                UserModel.email_verified_at.is_(None),
            )
            .values(email_verified_at=now)
            .returning(UserModel.id)
        )
        result = await self._session.execute(stmt)
        if result.first() is None:
            return None
        await self._session.flush()
        return await self._users.get_by_id(user_id)
