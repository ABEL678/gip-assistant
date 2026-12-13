"""Тесты email-подтверждения по короткому коду (задача 6.1a).

Роут-тесты — по образцу `test_auth_routes.py`: httpx.AsyncClient +
ASGITransport, отдельный FastAPI app, подмена зависимостей через
`dependency_overrides`. Почта — дублёр `FakeEmailSender` (сеть не трогаем),
выдачи кодов — in-memory репозиторий. Сервис при этом настоящий: проверяется
и проводка DI, и правила (TTL, одноразовость, лимит попыток, анти-оракул).

Что изменилось против версии «ссылка с токеном» (решение владельца
15.12.2026): в письме больше нет URL с токеном, есть код из 6 цифр; он
вводится на странице фронта и уходит телом POST вместе с email. Тесты ниже
проверяют именно код и то, что старый путь (токен в ссылке) удалён.
"""

import logging
import re
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import UserRepository
from backend.src.domain.services import email_verification_service
from backend.src.domain.services.email_verification_service import hash_code
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.email_verification_test_utils import (
    FakeEmailSender,
    FakeEmailVerificationRepository,
    utc_now,
)

TEST_SECRET = "test-secret"
PASSWORD = "secret123"
#: Дефолтный лимит попыток из настроек (используется, если тест не меняет).
DEFAULT_MAX_ATTEMPTS = 5
INVALID_DETAIL = "Код неверен или больше не действует — запросите новое письмо"
EXPIRED_DETAIL = "Срок действия кода истёк — запросите новое письмо"


class _UserRepo(UserRepository):
    """In-memory UserRepository, разделяющий словарь с репозиторием кодов."""

    def __init__(self, users: dict[UUID, User]) -> None:
        self.users = users

    async def get_by_id(self, user_id: UUID) -> User | None:
        return self.users.get(user_id)

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        for user in self.users.values():
            if user.telegram_id == telegram_id:
                return user
        return None

    async def get_by_email(self, email: str) -> User | None:
        for user in self.users.values():
            if user.email == email:
                return user
        return None

    async def get_all_with_telegram(self) -> list[User]:
        return [u for u in self.users.values() if u.is_active and u.telegram_id]

    async def save(self, user: User) -> User:
        self.users[user.id] = user
        return user


@pytest.fixture
def users() -> dict[UUID, User]:
    return {}


@pytest.fixture
def sender() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def tokens(users) -> FakeEmailVerificationRepository:
    return FakeEmailVerificationRepository(users)


@pytest.fixture
async def client(users, sender, tokens, monkeypatch):
    from backend.src.adapters.api import dependencies as deps
    from backend.src.adapters.api.dependencies import (
        get_email_sender,
        get_email_verification_repo,
        get_password_hasher,
        get_token_service,
        get_user_repo,
    )
    from backend.src.adapters.api.routes.auth import router as auth_router
    from backend.src.adapters.security.argon2_password_hasher import (
        Argon2PasswordHasher,
    )

    # Кулдаун повторной выдачи по умолчанию выключен: он проверяется отдельным
    # классом TestResendCooldown, а остальным тестам нужен предсказуемый поток.
    monkeypatch.setattr(
        deps.settings,
        "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS",
        0,
        raising=True,
    )
    # Ключ HMAC кода — фиксированный, иначе тест не сможет посчитать хеш,
    # который сервис положил в БД (значение берётся из настроек, не из литерала).
    monkeypatch.setattr(
        deps.settings,
        "EMAIL_VERIFICATION_CODE_SECRET",
        TEST_SECRET,
        raising=True,
    )

    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_user_repo] = lambda: _UserRepo(users)
    app.dependency_overrides[get_email_verification_repo] = lambda: tokens
    app.dependency_overrides[get_email_sender] = lambda: sender
    app.dependency_overrides[get_password_hasher] = lambda: Argon2PasswordHasher()
    app.dependency_overrides[get_token_service] = lambda: JoseTokenService(
        secret=TEST_SECRET, alg="HS256", expire_minutes=15
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
def max_attempts(monkeypatch):
    """Установить лимит попыток ввода кода на время теста."""

    def _install(value: int) -> None:
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "EMAIL_VERIFICATION_MAX_ATTEMPTS",
            value,
            raising=True,
        )

    return _install


@pytest.fixture
def fixed_codes(monkeypatch):
    """Подменить генератор кодов детерминированной последовательностью.

    Нужен там, где сравниваются два письма подряд: случайные 6 цифр могут
    совпасть (1 из 10^6), и тест стал бы редкоплавающим.
    """

    def _install(*codes: str) -> None:
        iterator = iter(codes)
        monkeypatch.setattr(
            email_verification_service,
            "generate_code",
            lambda: next(iterator),
        )

    return _install


async def _register(
    client: AsyncClient, email: str = "ivan@example.com", name: str = "Иван"
) -> httpx.Response:
    return await client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": PASSWORD},
    )


async def _verify(
    client: AsyncClient, code: str, email: str = "ivan@example.com"
) -> httpx.Response:
    return await client.post(
        "/api/auth/verify-email", json={"email": email, "code": code}
    )


class TestSending:
    """Письмо уходит через порт при регистрации и содержит код, не ссылку."""

    async def test_register_sends_letter_with_code(self, client, sender):
        response = await _register(client)

        assert response.status_code == 201, response.text
        assert len(sender.sent) == 1
        to, subject, text = sender.sent[0]
        assert to == "ivan@example.com"
        assert subject
        # Код из 6 цифр есть, ссылки с токеном нет (путь по ссылке удалён).
        assert re.search(r"\b\d{6}\b", text)
        assert "token=" not in text
        # Пользователь создан неподтверждённым, ответ кода не содержит.
        assert response.json()["email_verified"] is False
        assert "code" not in response.json()
        assert "token" not in response.json()

    async def test_register_survives_smtp_failure(self, client, sender, users):
        """Отказ транспорта не отменяет регистрацию (201, учётка есть)."""
        sender.fail = True

        response = await _register(client)

        assert response.status_code == 201, response.text
        assert len(users) == 1

    async def test_code_never_logged(self, client, sender, tokens, caplog):
        """Ни код, ни его хеш не попадают в логи при выдаче и погашении."""
        with caplog.at_level(logging.DEBUG):
            await _register(client)
            code = sender.last_code()
            assert code
            stored = tokens.tokens[0].token_hash
            assert (await _verify(client, code)).status_code == 200

        assert code not in caplog.text
        # Хеш тоже не логируется (иначе лимит попыток обходится офлайн).
        assert stored not in caplog.text


class TestVerify:
    """POST /api/auth/verify-email (email + код в теле)."""

    async def test_valid_code_confirms_email(self, client, sender, users):
        await _register(client)
        code = sender.last_code()

        response = await _verify(client, code)

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["email"] == "ivan@example.com"
        assert data["email_verified"] is True
        assert "code" not in data
        assert "token" not in data
        stored = next(iter(users.values()))
        assert stored.email_verified_at is not None

    async def test_code_is_single_use(self, client, sender):
        """Повторное использование погашенного кода — 400."""
        await _register(client)
        code = sender.last_code()
        assert (await _verify(client, code)).status_code == 200

        replay = await _verify(client, code)

        assert replay.status_code == 400
        assert replay.json()["detail"] == INVALID_DETAIL

    async def test_wrong_code_rejected(self, client, sender, users):
        """Неверный код — 400, адрес не подтверждён."""
        await _register(client)
        code = sender.last_code()
        wrong = "000000" if code != "000000" else "111111"

        response = await _verify(client, wrong)

        assert response.status_code == 400
        assert response.json()["detail"] == INVALID_DETAIL
        assert next(iter(users.values())).email_verified_at is None

    async def test_expired_code_gone(self, client, sender, users, tokens):
        """Протухший код — 410 (письмо надо запросить заново)."""
        await _register(client)
        user = next(iter(users.values()))
        expired_code = "424242"
        await tokens.create(
            user_id=user.id,
            token_hash=hash_code(user.id, expired_code, TEST_SECRET),
            expires_at=utc_now() - timedelta(minutes=1),
        )

        response = await _verify(client, expired_code)

        assert response.status_code == 410
        assert response.json()["detail"] == EXPIRED_DETAIL
        assert user.email_verified_at is None

    async def test_unknown_email_bad_request(self, client):
        """Неизвестный адрес — тот же 400 и тот же detail (анти-оракул)."""
        response = await _verify(client, "123456", email="nobody@example.com")

        assert response.status_code == 400
        assert response.json()["detail"] == INVALID_DETAIL

    async def test_foreign_code_confirms_only_its_owner(
        self, client, sender, users
    ):
        """Код одного пользователя не подтверждает другого (привязка к email)."""
        await _register(client, email="ivan@example.com", name="Иван")
        ivan_code = sender.last_code()
        await _register(client, email="petr@example.com", name="Пётр")

        # Код Ивана на адресе Петра не проходит: у Петра своя выдача.
        assert (
            await _verify(client, ivan_code, email="petr@example.com")
        ).status_code == 400
        petr = next(u for u in users.values() if u.email == "petr@example.com")
        assert petr.email_verified_at is None

        # А на своём адресе — работает.
        assert (await _verify(client, ivan_code)).status_code == 200
        ivan = next(u for u in users.values() if u.email == "ivan@example.com")
        assert ivan.email_verified_at is not None

    async def test_code_format_validated(self, client):
        """Не 6 цифр — 422 (Pydantic), поход в БД не выполняется."""
        for bad in ["short", "abcdef", "12345", "1234567"]:
            response = await client.post(
                "/api/auth/verify-email",
                json={"email": "ivan@example.com", "code": bad},
            )

            assert response.status_code == 422, bad

    async def test_old_link_path_removed(self, client, sender):
        """Старый контракт (только `token` в теле) больше не принимается."""
        await _register(client)

        response = await client.post(
            "/api/auth/verify-email",
            json={"token": "old-token-value-1234567890"},
        )

        assert response.status_code == 422


class TestAttemptLimit:
    """Лимит попыток ввода кода (защита от перебора 6 цифр)."""

    async def test_exhausted_attempts_block_code(
        self, client, sender, users, tokens, max_attempts
    ):
        await _register(client)
        code = sender.last_code()
        wrong = "000000" if code != "000000" else "111111"
        max_attempts(3)

        # Три неверных ввода: последний исчерпывает лимит.
        for _ in range(3):
            response = await _verify(client, wrong)
            assert response.status_code == 400
            assert response.json()["detail"] == INVALID_DETAIL

        # Код заблокирован: даже верный больше не принимается.
        blocked = await _verify(client, code)

        assert blocked.status_code == 400
        assert blocked.json()["detail"] == INVALID_DETAIL
        assert next(iter(users.values())).email_verified_at is None
        # Исчерпанный код погашен в БД — нужен новый запрос письма.
        assert all(token.used_at is not None for token in tokens.tokens)

    async def test_correct_code_survives_failed_attempts_under_limit(
        self, client, sender, users, max_attempts
    ):
        """Пока лимит не исчерпан, верный код принимается."""
        await _register(client)
        code = sender.last_code()
        wrong = "000000" if code != "000000" else "111111"
        max_attempts(3)

        assert (await _verify(client, wrong)).status_code == 400
        assert (await _verify(client, wrong)).status_code == 400
        assert (await _verify(client, code)).status_code == 200
        assert next(iter(users.values())).email_verified_at is not None

    async def test_resend_after_block_works(self, client, sender, max_attempts):
        """После блокировки новое письмо даёт рабочий код."""
        await _register(client)
        code = sender.last_code()
        wrong = "000000" if code != "000000" else "111111"
        max_attempts(2)
        for _ in range(2):
            await _verify(client, wrong)
        assert (await _verify(client, code)).status_code == 400

        await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert (await _verify(client, sender.last_code())).status_code == 200


class TestUnverifiedUserBehaviour:
    """Правило выбрано минимально-инвазивным: вход не блокируется."""

    async def test_login_allowed_and_flag_false(self, client, sender, users):
        await _register(client)

        response = await client.post(
            "/api/auth/login",
            json={"email": "ivan@example.com", "password": PASSWORD},
        )

        assert response.status_code == 200, response.text
        assert response.json()["user"]["email_verified"] is False
        assert "password_hash" not in response.json()["user"]

    async def test_login_shows_flag_after_confirmation(self, client, sender):
        await _register(client)
        code = sender.last_code()
        assert (await _verify(client, code)).status_code == 200

        response = await client.post(
            "/api/auth/login",
            json={"email": "ivan@example.com", "password": PASSWORD},
        )

        assert response.status_code == 200
        assert response.json()["user"]["email_verified"] is True


class TestResend:
    """POST /api/auth/resend-verification."""

    async def test_resend_unknown_email_is_uniform_202(self, client, sender):
        """Неизвестный адрес — тот же 202, письма нет (анти-оракул)."""
        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "nobody@example.com"},
        )

        assert response.status_code == 202
        assert sender.sent == []

    async def test_resend_invalidates_previous_code(
        self, client, sender, fixed_codes
    ):
        fixed_codes("111111", "222222")
        await _register(client)
        first_code = sender.last_code()

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        assert len(sender.sent) == 2
        second_code = sender.last_code()
        assert second_code == "222222"
        # Прежний код погашен перевыпуском, новый работает.
        assert (await _verify(client, first_code)).status_code == 400
        assert (await _verify(client, second_code)).status_code == 200

    async def test_resend_for_verified_user_sends_nothing(self, client, sender):
        await _register(client)
        assert (await _verify(client, sender.last_code())).status_code == 200
        sent_before = len(sender.sent)

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        assert len(sender.sent) == sent_before

    async def test_resend_survives_smtp_failure(self, client, sender):
        await _register(client)
        sender.fail = True

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202

    async def test_failed_send_keeps_previous_code_alive(
        self, client, sender, tokens
    ):
        """Аудит M2: отказ SMTP не гасит живой код (порядок отправка→гашение)."""
        await _register(client)
        first_code = sender.last_code()
        sender.fail = True

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        # Неудачная выдача скомпенсирована: живой осталась ровно прежняя.
        pending = [t for t in tokens.tokens if t.used_at is None]
        assert len(pending) == 1
        assert (await _verify(client, first_code)).status_code == 200

    async def test_resend_does_not_leave_two_live_codes(
        self, client, sender, tokens
    ):
        """Успешная отправка гасит прежние коды — живой остаётся одна."""
        await _register(client)
        await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert len([t for t in tokens.tokens if t.used_at is None]) == 1


class TestResendCooldown:
    """Аудит M1: кулдаун повторной выдачи — из настроек, не константа."""

    async def test_resend_within_cooldown_is_suppressed(
        self, client, sender, tokens, monkeypatch
    ):
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS",
            600,
            raising=True,
        )
        await _register(client)
        first_code = sender.last_code()

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        # Наружу — тот же 202 (анти-оракул), письма нет, живой код цел.
        assert response.status_code == 202
        assert len(sender.sent) == 1
        assert (await _verify(client, first_code)).status_code == 200

    async def test_zero_cooldown_allows_immediate_resend(
        self, client, sender, monkeypatch
    ):
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS",
            0,
            raising=True,
        )
        await _register(client)

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        assert len(sender.sent) == 2

    async def test_cooldown_setting_is_read_from_settings(
        self, users, sender, tokens, monkeypatch
    ):
        """Проводка: сервис берёт кулдаун из настроек, а не из литерала."""
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS",
            45,
            raising=True,
        )

        service = deps.get_email_verification_service(
            tokens, _UserRepo(users), sender
        )

        assert service._resend_cooldown == timedelta(seconds=45)

    async def test_failed_send_does_not_start_cooldown(
        self, client, sender, tokens, users, monkeypatch
    ):
        """Отказ SMTP не должен запирать пользователя в кулдауне.

        Выдача, скомпенсированная из-за отказа транспорта, не считается
        «отправленной»: иначе пользователь с упавшим SMTP ждал бы кулдаун
        впустую. Прежний код при этом остаётся живым (M2).
        """
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS",
            600,
            raising=True,
        )
        await _register(client)
        # Сдвигаем выдачу регистрации за окно кулдауна: иначе подавлена
        # оказалась бы сама повторная отправка, а не проверяемое свойство.
        user = next(iter(users.values()))
        first_code = sender.last_code()
        expected_hash = hash_code(user.id, first_code, TEST_SECRET)
        for stored in tokens.tokens:
            if stored.token_hash != expected_hash:
                continue
            tokens.created_at[stored.token_hash] = utc_now() - timedelta(
                minutes=10
            )

        sender.fail = True
        assert (
            await client.post(
                "/api/auth/resend-verification",
                json={"email": "ivan@example.com"},
            )
        ).status_code == 202
        sender.fail = False

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        assert len(sender.sent) == 2


class TestCodeRules:
    """Правила выдачи кода (сервисный уровень)."""

    async def test_code_expiry_follows_configured_ttl(
        self, client, sender, tokens
    ):
        """Срок жизни — EMAIL_VERIFICATION_TOKEN_TTL_HOURS (24 ч по умолчанию)."""
        await _register(client)

        assert len(tokens.tokens) == 1
        ttl = tokens.tokens[0].expires_at - utc_now()
        assert timedelta(hours=23, minutes=55) < ttl < timedelta(hours=24, minutes=5)

    async def test_code_expiry_follows_non_default_ttl(
        self, client, tokens, monkeypatch
    ):
        """Аудит S3: не-дефолтное значение настроек реально доезжает до кода."""
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings, "EMAIL_VERIFICATION_TOKEN_TTL_HOURS", 2, raising=True
        )

        await _register(client)

        ttl = tokens.tokens[0].expires_at - utc_now()
        assert timedelta(hours=1, minutes=55) < ttl < timedelta(hours=2, minutes=5)

    async def test_letter_uses_configured_base_url(
        self, client, sender, monkeypatch
    ):
        """Аудит M4: адрес страницы ввода кода берётся из APP_PUBLIC_BASE_URL."""
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "APP_PUBLIC_BASE_URL",
            "https://gip.example.ru",
            raising=True,
        )

        await _register(client)

        text = sender.last_text()
        assert "https://gip.example.ru/verify-email" in text
        # Секрета в URL нет: только код.
        assert "token=" not in text

    async def test_stored_value_is_hmac_not_raw_code(
        self, client, sender, tokens, users
    ):
        await _register(client)

        code = sender.last_code()
        user = next(iter(users.values()))
        stored = tokens.tokens[0].token_hash
        assert stored != code
        assert stored == hash_code(user.id, code, TEST_SECRET)
        assert len(stored) == 64

    async def test_same_code_for_two_users_hashes_differently(
        self, client, sender, fixed_codes, users, tokens
    ):
        """Привязка хеша к user_id снимает коллизии кодов."""
        fixed_codes("123456", "123456")
        await _register(client, email="ivan@example.com", name="Иван")
        await _register(client, email="petr@example.com", name="Пётр")

        hashes = {token.token_hash for token in tokens.tokens}
        assert len(hashes) == 2

    async def test_telegram_user_without_email_gets_nothing(self, users, sender):
        """Учётка без email: подтверждать нечего, письмо не отправляется."""
        from backend.src.domain.services.email_verification_service import (
            EmailVerificationService,
        )

        user = User(name="Телеграм", telegram_id=1, role=UserRole.OBSERVER)
        users[user.id] = user
        service = EmailVerificationService(
            token_repo=FakeEmailVerificationRepository(users),
            user_repo=_UserRepo(users),
            email_port=sender,
            code_secret=TEST_SECRET,
        )

        assert await service.send_verification(user) is False
        assert sender.sent == []
