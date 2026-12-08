"""Тесты save() репозитория User: merge не затирает прежний password_hash."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.domain.entities.user import User

OLD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$old$signature"


def _session(existing: UserModel | None) -> AsyncMock:
    """AsyncMock-сессия: get() → existing, merge() → переданная модель."""
    session = AsyncMock()
    session.get.return_value = existing
    session.merge.side_effect = lambda model: model
    return session


@pytest.mark.asyncio
async def test_save_keeps_existing_password_hash():
    """Доменный User без password_hash не затирает хэш в БД."""
    user_id = uuid4()
    existing = UserModel(
        id=user_id,
        name="Иван",
        role="DESIGNER",
        email="ivan@example.com",
        is_active=True,
        password_hash=OLD_HASH,
    )
    session = _session(existing)
    repo = SqlAlchemyUserRepository(session)

    saved = await repo.save(
        User(id=user_id, name="Иван", email="ivan@example.com")
    )

    merged_model = session.merge.call_args.args[0]
    assert merged_model.password_hash == OLD_HASH
    assert saved.password_hash == OLD_HASH


@pytest.mark.asyncio
async def test_save_writes_new_password_hash():
    """Новый хэш из домена записывается как есть."""
    user_id = uuid4()
    session = _session(existing=None)
    repo = SqlAlchemyUserRepository(session)
    new_hash = "$argon2id$v=19$m=65536,t=3,p=4$new$signature"

    saved = await repo.save(
        User(id=user_id, name="Иван", password_hash=new_hash)
    )

    merged_model = session.merge.call_args.args[0]
    assert merged_model.password_hash == new_hash
    assert saved.password_hash == new_hash
    session.get.assert_not_called()


@pytest.mark.asyncio
async def test_save_new_user_without_password_hash():
    """Новый пользователь без хэша (telegram) — password_hash = None."""
    user_id = uuid4()
    session = _session(existing=None)
    repo = SqlAlchemyUserRepository(session)

    saved = await repo.save(
        User(id=user_id, name="Иван", telegram_id=123456789)
    )

    merged_model = session.merge.call_args.args[0]
    assert merged_model.password_hash is None
    assert saved.password_hash is None
