"""Интеграция revoked_tokens: атомарный single-use (шаг 6.1).

Тест работает на живой БД, поэтому обязан убирать за собой: пользователь и его
записи `revoked_tokens` удаляются в teardown фикстуры (`finally`), иначе каждый
прогон оставляет строку `revoked-…@example.com` (приёмочный аудит P-6).
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete

from backend.src.adapters.db.models.revoked_token import (
    RevokedTokenModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories import (
    SqlAlchemyRevokedTokenRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.user import User


@pytest.fixture
async def revoked_user_id() -> AsyncIterator[UUID]:
    """Пользователь single-use теста с гарантированной уборкой.

    Уборка — в `finally`: фикстура не должна оставлять мусор в `gip_assistant`
    ни при успехе, ни при падении теста (`ON DELETE CASCADE` у
    `revoked_tokens.user_id` доделает остальное, но записи удаляем явно, чтобы
    они не зависели от настроек FK).
    """
    async with AsyncSessionLocal() as session:
        user = await SqlAlchemyUserRepository(session).save(
            User(name="Revoked", email=f"revoked-{uuid4()}@example.com")
        )
        await session.commit()
        user_id: UUID = user.id

    try:
        yield user_id
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(RevokedTokenModel).where(
                    RevokedTokenModel.user_id == user_id
                )
            )
            await session.execute(delete(UserModel).where(UserModel.id == user_id))
            await session.commit()


@pytest.mark.asyncio
async def test_revoke_is_atomic_single_use(revoked_user_id: UUID) -> None:
    jti = uuid4()
    expires = datetime.now(UTC) + timedelta(days=1)

    async def attempt() -> bool:
        async with AsyncSessionLocal() as session:
            repo = SqlAlchemyRevokedTokenRepository(session)
            claimed = await repo.revoke_if_absent(
                jti=jti,
                user_id=revoked_user_id,
                token_type="refresh",
                expires_at=expires,
                reason="rotation",
            )
            await session.commit()
            return claimed

    results = await asyncio.gather(attempt(), attempt())
    assert sorted(results) == [False, True]
