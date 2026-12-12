"""Тесты email-подтверждения (задача 6.1a).

Роут-тесты — по образцу `test_auth_routes.py`: httpx.AsyncClient +
ASGITransport, отдельный FastAPI app, подмена зависимостей через
`dependency_overrides`. Почта — дублёр `FakeEmailSender` (сеть не трогаем),
токены — in-memory репозиторий. Сервис при этом настоящий: проверяется и
проводка DI, и правила (TTL, одноразовость, анти-оракул).
"""

import logging
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import UserRepository
from backend.src.domain.services.email_verification_service import hash_token
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.email_verification_test_utils import (
    FakeEmailSender,
    FakeEmailVerificationRepository,
    utc_now,
)

TEST_SECRET = "test-secret"
PASSWORD = "secret123"


class _UserRepo(UserRepository):
    """In-memory UserRepository, разделяющий словарь с репозиторием токенов."""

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


async def _register(
    client: AsyncClient, email: str = "ivan@example.com", name: str = "Иван"
) -> httpx.Response:
    return await client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": PASSWORD},
    )


async def _verify(client: AsyncClient, token: str) -> httpx.Response:
    return await client.post("/api/auth/verify-email", json={"token": token})


class TestSending:
    """Письмо уходит через порт при регистрации."""

    async def test_register_sends_letter_with_link(self, client, sender):
        response = await _register(client)

        assert response.status_code == 201, response.text
        assert len(sender.sent) == 1
        to, subject, text = sender.sent[0]
        assert to == "ivan@example.com"
        assert subject
        assert "verify-email?token=" in text
        # Пользователь создан неподтверждённым, ответ токена не содержит.
        assert response.json()["email_verified"] is False
        assert "token" not in response.json()

    async def test_register_survives_smtp_failure(self, client, sender, users):
        """Отказ транспорта не отменяет регистрацию (201, учётка есть)."""
        sender.fail = True

        response = await _register(client)

        assert response.status_code == 201, response.text
        assert len(users) == 1

    async def test_token_never_logged(self, client, sender, caplog):
        """Raw-токен не попадает в логи ни при выдаче, ни при погашении."""
        with caplog.at_level(logging.DEBUG):
            await _register(client)
            raw_token = sender.last_token()
            assert raw_token
            assert (await _verify(client, raw_token)).status_code == 200

        assert raw_token not in caplog.text


class TestVerify:
    """POST /api/auth/verify-email."""

    async def test_valid_token_confirms_email(self, client, sender, users):
        await _register(client)
        raw_token = sender.last_token()

        response = await _verify(client, raw_token)

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["email"] == "ivan@example.com"
        assert data["email_verified"] is True
        assert "token" not in data
        stored = next(iter(users.values()))
        assert stored.email_verified_at is not None

    async def test_token_is_single_use(self, client, sender):
        """Повторное использование погашенного токена — 400."""
        await _register(client)
        raw_token = sender.last_token()
        assert (await _verify(client, raw_token)).status_code == 200

        replay = await _verify(client, raw_token)

        assert replay.status_code == 400
        assert "недействительна" in replay.json()["detail"]

    async def test_expired_token_gone(self, client, sender, users, tokens):
        """Протухший токен — 410 (письмо надо запросить заново)."""
        await _register(client)
        user = next(iter(users.values()))
        expired_raw = "expired-token-value-1234567890"
        await tokens.create(
            user_id=user.id,
            token_hash=hash_token(expired_raw),
            expires_at=utc_now() - timedelta(minutes=1),
        )

        response = await _verify(client, expired_raw)

        assert response.status_code == 410
        assert "истёк" in response.json()["detail"]
        assert user.email_verified_at is None

    async def test_unknown_token_bad_request(self, client):
        """Неизвестный (чужой/мусорный) токен — 400, без различий в detail."""
        response = await _verify(client, "some-random-token-value")

        assert response.status_code == 400
        assert response.json()["detail"] == "Ссылка недействительна или уже использована"

    async def test_foreign_token_confirms_only_its_owner(
        self, client, sender, users
    ):
        """Токен подтверждает только своего владельца, не «текущего» другого."""
        await _register(client, email="ivan@example.com", name="Иван")
        ivan_token = sender.last_token()
        await _register(client, email="petr@example.com", name="Пётр")

        assert (await _verify(client, ivan_token)).status_code == 200

        ivan = next(u for u in users.values() if u.email == "ivan@example.com")
        petr = next(u for u in users.values() if u.email == "petr@example.com")
        assert ivan.email_verified_at is not None
        assert petr.email_verified_at is None

    async def test_short_token_rejected_by_validation(self, client):
        """Слишком короткое значение — 422 (Pydantic), а не поход в БД."""
        response = await _verify(client, "short")

        assert response.status_code == 422


class TestUnverifiedUserBehaviour:
    """Правило выбрано минимально-инвазивным: вход не блокируется."""

    async def test_login_allowed_and_flag_false(
        self, client, sender, users
    ):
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
        raw_token = sender.last_token()
        assert (await _verify(client, raw_token)).status_code == 200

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

    async def test_resend_invalidates_previous_token(self, client, sender):
        await _register(client)
        first_token = sender.last_token()

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        assert len(sender.sent) == 2
        second_token = sender.last_token()
        assert second_token != first_token
        # Прежняя ссылка погашена перевыпуском, новая работает.
        assert (await _verify(client, first_token)).status_code == 400
        assert (await _verify(client, second_token)).status_code == 200

    async def test_resend_for_verified_user_sends_nothing(self, client, sender):
        await _register(client)
        assert (await _verify(client, sender.last_token())).status_code == 200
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

    async def test_failed_send_keeps_previous_link_alive(
        self, client, sender, tokens
    ):
        """Аудит M2: отказ SMTP не гасит живую ссылку (порядок отправка→гашение)."""
        await _register(client)
        first_token = sender.last_token()
        sender.fail = True

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        assert response.status_code == 202
        # Неудачная выдача скомпенсирована: живой осталась ровно прежняя ссылка.
        pending = [t for t in tokens.tokens if t.used_at is None]
        assert len(pending) == 1
        assert (await _verify(client, first_token)).status_code == 200

    async def test_resend_does_not_leave_two_live_links(
        self, client, sender, tokens
    ):
        """Успешная отправка гасит прежние ссылки — живой остаётся одна."""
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
        first_token = sender.last_token()

        response = await client.post(
            "/api/auth/resend-verification",
            json={"email": "ivan@example.com"},
        )

        # Наружу — тот же 202 (анти-оракул), письма нет, живая ссылка цела.
        assert response.status_code == 202
        assert len(sender.sent) == 1
        assert (await _verify(client, first_token)).status_code == 200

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
        self, client, sender, tokens, monkeypatch
    ):
        """Отказ SMTP не должен запирать пользователя в кулдауне.

        Выдача, скомпенсированная из-за отказа транспорта, не считается
        «отправленной»: иначе пользователь с упавшим SMTP ждал бы кулдаун
        впустую. Прежняя ссылка при этом остаётся живой (M2).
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
        first_token = sender.last_token()
        for stored in tokens.tokens:
            if stored.token_hash == hash_token(first_token):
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


class TestTokenRules:
    """Правила выдачи токена (сервисный уровень)."""

    async def test_token_expiry_follows_configured_ttl(
        self, client, sender, tokens
    ):
        """Срок жизни — EMAIL_VERIFICATION_TOKEN_TTL_HOURS (24 ч по умолчанию)."""
        await _register(client)

        assert len(tokens.tokens) == 1
        ttl = tokens.tokens[0].expires_at - utc_now()
        assert timedelta(hours=23, minutes=55) < ttl < timedelta(hours=24, minutes=5)

    async def test_token_expiry_follows_non_default_ttl(
        self, client, tokens, monkeypatch
    ):
        """Аудит S3: не-дефолтное значение настроек реально доезжает до токена."""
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
        """Аудит M4: база ссылки берётся из APP_PUBLIC_BASE_URL, не из литерала."""
        from backend.src.adapters.api import dependencies as deps

        monkeypatch.setattr(
            deps.settings,
            "APP_PUBLIC_BASE_URL",
            "https://gip.example.ru",
            raising=True,
        )

        await _register(client)

        assert "https://gip.example.ru/verify-email?token=" in sender.last_text()

    async def test_stored_value_is_hash_not_raw_token(self, client, sender, tokens):
        await _register(client)

        raw_token = sender.last_token()
        stored = tokens.tokens[0].token_hash
        assert stored != raw_token
        assert stored == hash_token(raw_token)
        assert len(stored) == 64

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
        )

        assert await service.send_verification(user) is False
        assert sender.sent == []
