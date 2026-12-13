"""Интеграционные тесты SQL-репозитория токенов подтверждения (аудит M3).

Все роут-тесты подтверждения работают на in-memory дублёре
(`email_verification_test_utils.py`), поэтому регрессию предиката
`used_at IS NULL AND expires_at > now` в SQL-адаптере они не поймали бы.
Здесь адаптер инстанцируется на настоящем PostgreSQL, в транзакции с
SAVEPOINT — данные теста откатываются (образец:
`test_external_id_link_repository.py`).

Отдельная группа тестов (`TestAttemptsSurviveRollback`) работает на
**закоммиченных** строках и в отдельных сессиях: счётчик попыток пишется
своей транзакцией (аудит B-1), поэтому savepoint-изоляция для него не
годится — незакоммиченная строка заблокировала бы второй UPDATE, а сам
смысл проверки в том, что счётчик переживает `rollback` транзакции запроса.
Такие строки убираются в `finally` фикстуры.

Ограничение: настоящая конкуренция двух соединений в savepoint-изоляции
невоспроизводима (второе соединение не увидит незакоммиченную строку),
поэтому проверяется последовательный повтор на реальном SQL — то самое
свойство, которое в коде держит предикат `WHERE` (в READ COMMITTED второй
UPDATE того же ряда блокируется и перепроверяет предикат на новой версии).
"""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, insert, select

from backend.src.adapters.db.models.email_verification_token import (
    EmailVerificationTokenModel,
)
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
    ExpiredVerificationCodeError,
    InvalidVerificationCodeError,
    VerificationCodeBlockedError,
    hash_code,
)
from backend.tests.email_verification_test_utils import FakeEmailSender

RAW_TOKEN = "integration-one-time-token-value-1234567890"
#: Ключ HMAC кода для этих тестов (сервис получает его параметром).
CODE_SECRET = "integration-code-secret"
CODE = "123456"


def hash_token(raw: str) -> str:
    """64-символьный хеш для репозиторных тестов.

    Репозиторию безразлично, что захэшировано (поиск идёт по `token_hash`),
    поэтому здесь sha256 от строки: сервисный `hash_code` привязывает хеш к
    `user_id` и требует ключ, что для проверки SQL-предикатов не нужно.
    """
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed_user(session) -> object:
    user_id, _email = await _seed_user_with_email(session)
    return user_id


async def _seed_user_with_email(session) -> tuple[object, str]:
    """Пользователь с уникальным адресом (email нужен подтверждению по коду)."""
    user_id = uuid4()
    email = f"ev-{uuid4().hex[:8]}@example.com"
    session.add(
        UserModel(
            id=user_id,
            name="Email Verification Test",
            email=email,
            role="OBSERVER",
            is_active=True,
        )
    )
    await session.flush()
    return user_id, email


def _service(session) -> EmailVerificationService:
    return EmailVerificationService(
        token_repo=SqlAlchemyEmailVerificationRepository(session),
        user_repo=SqlAlchemyUserRepository(session),
        email_port=FakeEmailSender(),
        max_attempts=3,
        code_secret=CODE_SECRET,
    )


async def _read_token_state(
    token_hash: str, session=None
) -> tuple[int, datetime | None] | None:
    """Состояние записи токена: число попыток и момент погашения.

    Без `session` читаем **своим** соединением: счётчик попыток пишется
    отдельной транзакцией (аудит B-1), и только чтение «снаружи» показывает
    то, что реально зафиксировано. Тесты внутри savepoint-транзакции обязаны
    передать свою сессию — их строки ещё не закоммичены и снаружи не видны.
    """
    if session is not None:
        return await _fetch_token_state(session, token_hash)
    async with AsyncSessionLocal() as own:
        return await _fetch_token_state(own, token_hash)


async def _fetch_token_state(
    session, token_hash: str
) -> tuple[int, datetime | None] | None:
    row = (
        await session.execute(
            select(
                EmailVerificationTokenModel.attempts,
                EmailVerificationTokenModel.used_at,
            ).where(EmailVerificationTokenModel.token_hash == token_hash)
        )
    ).first()
    if row is None:
        return None
    return int(row[0]), row[1]


async def _confirm_in_request(email: str, code: str, max_attempts: int) -> None:
    """Повторить `POST /api/auth/verify-email` так, как это делает запрос.

    Своя сессия на вызов + `rollback` на исключении — ровно то, что делает
    `get_db_session` при `HTTPException(400)`.
    """
    async with AsyncSessionLocal() as session:
        service = EmailVerificationService(
            token_repo=SqlAlchemyEmailVerificationRepository(session),
            user_repo=SqlAlchemyUserRepository(session),
            email_port=FakeEmailSender(),
            max_attempts=max_attempts,
            code_secret=CODE_SECRET,
        )
        try:
            await service.confirm_by_code(email, code)
        except Exception:
            await session.rollback()
            raise


@pytest.fixture
async def committed_user_and_code():
    """Пользователь и живой код, **зафиксированные** в БД.

    Нужны там, где счётчик попыток пишется отдельным соединением: строка,
    созданная в savepoint-транзакции теста, заблокировала бы этот UPDATE.
    Уборка — в `finally` (тестовый откат такие строки не уносит).
    """
    user_id = uuid4()
    email = f"ev-{uuid4().hex[:8]}@example.com"
    code_hash = hash_code(user_id, CODE, CODE_SECRET)
    async with AsyncSessionLocal() as session:
        session.add(
            UserModel(
                id=user_id,
                name="Email Verification Attempts",
                email=email,
                role="OBSERVER",
                is_active=True,
            )
        )
        await session.flush()
        await session.execute(
            insert(EmailVerificationTokenModel).values(
                user_id=user_id,
                token_hash=code_hash,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await session.commit()
    try:
        yield user_id, email, code_hash
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(EmailVerificationTokenModel).where(
                    EmailVerificationTokenModel.user_id == user_id
                )
            )
            await session.execute(
                delete(UserModel).where(UserModel.id == user_id)
            )
            await session.commit()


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
        state = await _read_token_state(token_hash, session)
        assert state is not None and state[1] is not None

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
        user_id, email = await _seed_user_with_email(session)
        service = _service(session)
        service._ttl = timedelta(hours=1)
        now = datetime.now(UTC)
        await service._token_repo.create(
            user_id=user_id,
            token_hash=hash_code(user_id, CODE, CODE_SECRET),
            expires_at=now + timedelta(hours=1),
        )

        confirmed = await service.confirm_by_code(email, CODE)
        assert confirmed.email_verified is True

        with pytest.raises(InvalidVerificationCodeError):
            await service.confirm_by_code(email, CODE)

    async def test_expired_code_raises_gone_error(self, session):
        user_id, email = await _seed_user_with_email(session)
        service = _service(session)
        await service._token_repo.create(
            user_id=user_id,
            token_hash=hash_code(user_id, CODE, CODE_SECRET),
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )

        with pytest.raises(ExpiredVerificationCodeError):
            await service.confirm_by_code(email, CODE)


class TestAttemptsOnRealSql:
    """Лимит попыток ввода кода держится на SQL, а не на коде сервиса."""

    async def test_register_failed_attempt_increments_and_blocks(
        self, committed_user_and_code
    ):
        # Строки закоммичены: инкремент пишется отдельным соединением (B-1).
        _user_id, _email, token_hash = committed_user_and_code
        now = datetime.now(UTC)

        async with AsyncSessionLocal() as session:
            repo = SqlAlchemyEmailVerificationRepository(session)
            assert await repo.register_failed_attempt(token_hash, now, 3) == 1
            assert await repo.register_failed_attempt(token_hash, now, 3) == 2
            # Третья неудача достигает лимита и гасит код одним UPDATE.
            assert await repo.register_failed_attempt(token_hash, now, 3) == 3
            # Четвёртая попытка ничего не накручивает на погашенной записи.
            assert await repo.register_failed_attempt(token_hash, now, 3) == 3
            # Погашенный код уже не принимается.
            assert await repo.consume(token_hash, now) is None

            state = await _read_token_state(token_hash)
            assert state is not None
            assert state[0] == 3
            assert state[1] is not None

    async def test_wrong_code_blocks_after_limit(self, committed_user_and_code):
        _user_id, email, token_hash = committed_user_and_code
        max_attempts = 3

        for _ in range(2):
            with pytest.raises(InvalidVerificationCodeError):
                await _confirm_in_request(email, "999999", max_attempts)
        with pytest.raises(VerificationCodeBlockedError):
            await _confirm_in_request(email, "999999", max_attempts)

        # Код заблокирован: верное значение тоже не принимается.
        with pytest.raises(InvalidVerificationCodeError):
            await _confirm_in_request(email, CODE, max_attempts)

    async def test_get_pending_for_user_returns_live_issue(self, session):
        user_id = await _seed_user(session)
        repo = SqlAlchemyEmailVerificationRepository(session)
        now = datetime.now(UTC)
        old_hash = hash_code(user_id, "111111", CODE_SECRET)
        await repo.create(
            user_id=user_id,
            token_hash=old_hash,
            expires_at=now + timedelta(hours=1),
        )
        assert await repo.get_pending_for_user(user_id) is not None

        await repo.invalidate(old_hash, now)
        assert await repo.get_pending_for_user(user_id) is None


class TestAttemptsSurviveRollback:
    """Счётчик попыток не откатывается вместе с бизнес-транзакцией (аудит B-1).

    Каждая попытка идёт «как запрос»: своя сессия + `rollback` на доменной
    ошибке (`get_db_session` при `HTTPException(400)`). Проверяется то, что
    нельзя увидеть на фейковом репозитории: счётчик зафиксирован в БД, после
    лимита код погашен, и верный код уже не принимается.
    """

    #: Значение `EMAIL_VERIFICATION_MAX_ATTEMPTS` по умолчанию (settings).
    MAX_ATTEMPTS = 5

    async def test_single_failed_attempt_survives_rollback(
        self, committed_user_and_code
    ):
        _user_id, email, token_hash = committed_user_and_code

        with pytest.raises(InvalidVerificationCodeError):
            await _confirm_in_request(email, "000000", self.MAX_ATTEMPTS)

        state = await _read_token_state(token_hash)
        assert state is not None
        # Без правки B-1 здесь был бы 0: инкремент откатывался вместе с 400.
        assert state[0] == 1
        assert state[1] is None

    async def test_code_blocked_after_five_rollbacks_and_counter_kept(
        self, committed_user_and_code
    ):
        _user_id, email, token_hash = committed_user_and_code

        for _ in range(self.MAX_ATTEMPTS - 1):
            with pytest.raises(InvalidVerificationCodeError):
                await _confirm_in_request(email, "000000", self.MAX_ATTEMPTS)

        with pytest.raises(VerificationCodeBlockedError):
            await _confirm_in_request(email, "000000", self.MAX_ATTEMPTS)

        state = await _read_token_state(token_hash)
        assert state is not None
        # Счётчик дошёл до лимита и сохранён, код погашен (блокировка).
        assert state[0] == self.MAX_ATTEMPTS
        assert state[1] is not None

        # Заблокированный код не принимает даже верное значение.
        with pytest.raises(InvalidVerificationCodeError):
            await _confirm_in_request(email, CODE, self.MAX_ATTEMPTS)

        # Шестая неудача на погашенной записи лимит не «раскручивает».
        with pytest.raises(InvalidVerificationCodeError):
            await _confirm_in_request(email, "000000", self.MAX_ATTEMPTS)
        state_after = await _read_token_state(token_hash)
        assert state_after is not None
        assert state_after[0] == self.MAX_ATTEMPTS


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
        old_state = await _read_token_state(old_hash, session)
        new_state = await _read_token_state(new_hash, session)
        assert old_state is not None and old_state[1] is not None
        assert new_state is not None and new_state[1] is None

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

        state = await _read_token_state(token_hash, session)
        assert state is not None and state[1] is not None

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
        assert await _read_token_state(stale_hash, session) is None
        assert await _read_token_state(live_hash, session) is not None
