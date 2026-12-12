"""Интеграционные тесты SQL-репозитория токенов подтверждения (аудит M3).

Все роут-тесты подтверждения работают на in-memory дублёре
(`email_verification_test_utils.py`), поэтому регрессию предиката
`used_at IS NULL AND expires_at > now` в SQL-адаптере они не поймали бы.
Здесь адаптер инстанцируется на настоящем PostgreSQL, в транзакции с
SAVEPOINT — данные теста откатываются (образец:
`test_external_id_link_repository.py`).

Ограничение: настоящая конкуренция двух соединений в savepoint-изоляции
невоспроизводима (второе соединение не увидит незакоммиченную строку),
поэтому проверяется последовательный повтор на реальном SQL — то самое
свойство, которое в коде держит предикат `WHERE` (в READ COMMITTED второй
UPDATE того же ряда блокируется и перепроверяет предикат на новой версии).
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.email_verification_repo import (
    SqlAlchemyEmailVerificationRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.services.email_verification_service import (
    EmailVerificationService,
    ExpiredVerificationTokenError,
    InvalidVerificationTokenError,
    hash_token,
)
from backend.tests.email_verification_test_utils import FakeEmailSender

RAW_TOKEN = "integration-one-time-token-value-1234567890"


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed_user(session) -> object:
    user_id = uuid4()
    session.add(
        UserModel(
            id=user_id,
            name="Email Verification Test",
            email=f"ev-{uuid4().hex[:8]}@example.com",
            role="OBSERVER",
            is_active=True,
        )
    )
    await session.flush()
    return user_id


def _service(session) -> EmailVerificationService:
    return EmailVerificationService(
        token_repo=SqlAlchemyEmailVerificationRepository(session),
        user_repo=SqlAlchemyUserRepository(session),
        email_port=FakeEmailSender(),
    )


class TestConsume:
    """Одноразовость держится на SQL, а не на коде сервиса."""

    async def test_second_consume_returns_none(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        token_hash = hash_token(RAW_TOKEN)
        await repo.create(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=now + timedelta(hours=1),
        )

        assert await repo.consume(token_hash, now) == user_id
        # Повтор на реальном SQL: предикат `used_at IS NULL` не проходит.
        assert await repo.consume(token_hash, now) is None
        # Погашение видно и через чтение.
        stored = await repo.get_by_token_hash(token_hash)
        assert stored is not None and stored.used_at is not None

    async def test_expired_token_is_not_consumed(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        token_hash = hash_token(RAW_TOKEN)
        await repo.create(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=now - timedelta(minutes=1),
        )

        assert await repo.consume(token_hash, now) is None

    async def test_mark_user_verified_sets_fact_once(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)

        user = await repo.mark_user_verified(user_id, now)
        assert user is not None and user.email_verified is True
        # Уже подтверждённый — предикат `email_verified_at IS NULL` держит.
        assert await repo.mark_user_verified(user_id, now + timedelta(seconds=1)) is None


class TestServiceOnRealSql:
    """Сервис поверх настоящего репозитория: один успех, второй — ошибка."""

    async def test_double_confirm_one_success_then_invalid(self, session):
        user_id = await _seed_user(session)
        service = _service(session)
        service._ttl = timedelta(hours=1)
        now = datetime.now(UTC)
        token_hash = hash_token(RAW_TOKEN)
        await service._token_repo.create(
            user_id=user_id, token_hash=token_hash, expires_at=now + timedelta(hours=1)
        )

        confirmed = await service.confirm(RAW_TOKEN)
        assert confirmed.email_verified is True

        with pytest.raises(InvalidVerificationTokenError):
            await service.confirm(RAW_TOKEN)

    async def test_expired_token_raises_gone_error(self, session):
        user_id = await _seed_user(session)
        service = _service(session)
        await service._token_repo.create(
            user_id=user_id,
            token_hash=hash_token(RAW_TOKEN),
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )

        with pytest.raises(ExpiredVerificationTokenError):
            await service.confirm(RAW_TOKEN)


class TestInvalidation:
    """Гашение прежних выдач и кулдаун — на реальном SQL."""

    async def test_invalidate_pending_keeps_new_token(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        old_hash = hash_token("old-token-value-1234567890")
        new_hash = hash_token("new-token-value-1234567890")
        for token_hash in (old_hash, new_hash):
            await repo.create(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=now + timedelta(hours=1),
            )

        assert await repo.invalidate_pending(user_id, now, keep_token_hash=new_hash) == 1
        assert (await repo.get_by_token_hash(old_hash)).used_at is not None
        assert (await repo.get_by_token_hash(new_hash)).used_at is None

    async def test_invalidate_single_token(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        token_hash = hash_token(RAW_TOKEN)
        await repo.create(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=now + timedelta(hours=1),
        )

        await repo.invalidate(token_hash, now)

        assert (await repo.get_by_token_hash(token_hash)).used_at is not None

    async def test_last_pending_issued_at_reflects_live_token(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)

        assert await repo.last_pending_issued_at(user_id) is None

        token_hash = hash_token(RAW_TOKEN)
        await repo.create(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=now + timedelta(hours=1),
        )
        issued = await repo.last_pending_issued_at(user_id)
        assert issued is not None

        # Погашенная выдача кулдаун не запускает (компенсация неудачной отправки).
        await repo.invalidate(token_hash, now)
        assert await repo.last_pending_issued_at(user_id) is None

    async def test_purge_expired_removes_only_stale_rows(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        stale_hash = hash_token("stale-token-value-1234567890")
        live_hash = hash_token("live-token-value-1234567890")
        await repo.create(
            user_id=user_id,
            token_hash=stale_hash,
            expires_at=now - timedelta(days=40),
        )
        await repo.create(
            user_id=user_id,
            token_hash=live_hash,
            expires_at=now + timedelta(hours=1),
        )

        removed = await repo.purge_expired(now - timedelta(days=30))

        assert removed == 1
        assert await repo.get_by_token_hash(stale_hash) is None
        assert await repo.get_by_token_hash(live_hash) is not None
