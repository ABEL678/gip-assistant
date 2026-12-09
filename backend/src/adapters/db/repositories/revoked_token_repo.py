"""SQLAlchemy-реализация RevokedTokenRepository (шаг 6.1)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.revoked_token import RevokedTokenModel
from backend.src.domain.ports.repositories import RevokedTokenRepository


class SqlAlchemyRevokedTokenRepository(RevokedTokenRepository):
    """Ревокации refresh-токенов: атомарный single-use через PK jti."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def revoke_if_absent(
        self,
        jti: UUID,
        user_id: UUID,
        token_type: str,
        expires_at: datetime,
        reason: str | None = None,
    ) -> bool:
        stmt = (
            insert(RevokedTokenModel)
            .values(
                jti=jti,
                user_id=user_id,
                token_type=token_type,
                expires_at=expires_at,
                reason=reason,
            )
            .on_conflict_do_nothing(index_elements=[RevokedTokenModel.jti])
            .returning(RevokedTokenModel.jti)
        )
        result = await self._session.execute(stmt)
        return result.first() is not None

    async def is_revoked(self, jti: UUID) -> bool:
        stmt = select(RevokedTokenModel.jti).where(RevokedTokenModel.jti == jti)
        result = await self._session.execute(stmt)
        return result.first() is not None

    async def delete_expired(self, now: datetime) -> int:
        stmt = delete(RevokedTokenModel).where(
            RevokedTokenModel.expires_at < now
        )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)
