"""Интеграция revoked_tokens: атомарный single-use (шаг 6.1)."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.db.repositories import (
    SqlAlchemyRevokedTokenRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.user import User


@pytest.mark.asyncio
async def test_revoke_is_atomic_single_use() -> None:
    async with AsyncSessionLocal() as session:
        user = await SqlAlchemyUserRepository(session).save(
            User(name="Revoked", email=f"revoked-{uuid4()}@example.com")
        )
        await session.commit()

    jti = uuid4()
    expires = datetime.now(UTC) + timedelta(days=1)

    async def attempt() -> bool:
        async with AsyncSessionLocal() as session:
            repo = SqlAlchemyRevokedTokenRepository(session)
            claimed = await repo.revoke_if_absent(
                jti=jti,
                user_id=user.id,
                token_type="refresh",
                expires_at=expires,
                reason="rotation",
            )
            await session.commit()
            return claimed

    results = await asyncio.gather(attempt(), attempt())
    assert sorted(results) == [False, True]
