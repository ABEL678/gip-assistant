"""Тесты auth-роутов (каркас Auth, веха 6).

Эталон test_premises_routes.py: httpx.AsyncClient + ASGITransport,
отдельный FastAPI app, подмена зависимостей через dependency_overrides.
"""

from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.security.argon2_password_hasher import (
    Argon2PasswordHasher,
)
from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import UserRepository
from backend.src.domain.value_objects.enums import UserRole

TEST_SECRET = "test-secret"


class FakeUserRepository(UserRepository):
    """In-memory UserRepository для тестов роутов."""

    def __init__(self) -> None:
        self.users: dict[UUID, User] = {}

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
        return [
            u for u in self.users.values() if u.is_active and u.telegram_id
        ]

    async def save(self, user: User) -> User:
        self.users[user.id] = user
        return user


@pytest.fixture
def user_repo() -> FakeUserRepository:
    return FakeUserRepository()


@pytest.fixture
def password_hasher() -> Argon2PasswordHasher:
    return Argon2PasswordHasher()


@pytest.fixture
def token_service() -> JoseTokenService:
    return JoseTokenService(
        secret=TEST_SECRET, alg="HS256", expire_minutes=15
    )


@pytest.fixture
async def client(user_repo, password_hasher, token_service):
    """AsyncClient с подменёнными зависимостями auth-роутов.

    Почтовый порт и репозиторий токенов подтверждения (задача 6.1a) тоже
    подменяются: регистрация отправляет письмо, и тест не должен ни ходить
    в SMTP, ни открывать сессию БД.
    """
    from backend.src.adapters.api.dependencies import (
        get_email_sender,
        get_email_verification_repo,
        get_password_hasher,
        get_token_service,
        get_user_repo,
    )
    from backend.src.adapters.api.routes.auth import router as auth_router
    from backend.tests.email_verification_test_utils import (
        FakeEmailSender,
        FakeEmailVerificationRepository,
    )

    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_user_repo] = lambda: user_repo
    app.dependency_overrides[get_password_hasher] = lambda: password_hasher
    app.dependency_overrides[get_token_service] = lambda: token_service
    app.dependency_overrides[get_email_verification_repo] = lambda: (
        FakeEmailVerificationRepository(user_repo.users)
    )
    app.dependency_overrides[get_email_sender] = lambda: FakeEmailSender()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def _register(
    client: AsyncClient,
    email: str = "ivan@example.com",
    password: str = "secret123",
    name: str = "Иван",
) -> httpx.Response:
    return await client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )


class TestRegister:
    """POST /api/auth/register."""

    async def test_register_created(self, client, user_repo):
        """Регистрация — 201, ответ без password_hash."""
        response = await _register(client)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Иван"
        assert data["email"] == "ivan@example.com"
        assert data["role"] == "OBSERVER"
        assert "id" in data
        assert "password_hash" not in data
        assert len(user_repo.users) == 1
        stored = next(iter(user_repo.users.values()))
        assert stored.password_hash is not None
        assert stored.password_hash != "secret123"

    async def test_register_duplicate_email_conflict(self, client):
        """Повторный email — 409."""
        assert (await _register(client)).status_code == 201

        response = await _register(client, name="Пётр")

        assert response.status_code == 409
        assert "email" in response.json()["detail"].lower()

    async def test_register_short_password_validation(self, client, user_repo):
        """Пароль < 8 символов — 422 (Pydantic), пользователь не создан."""
        response = await _register(client, password="short")

        assert response.status_code == 422
        assert user_repo.users == {}

    async def test_register_invalid_email_validation(self, client):
        """Невалидный email — 422."""
        response = await _register(client, email="not-an-email")

        assert response.status_code == 422


class TestLogin:
    """POST /api/auth/login."""

    async def test_login_returns_valid_token(
        self, client, token_service, user_repo
    ):
        """Логин — 200, access_token декодируется в ID пользователя."""
        await _register(client)

        response = await client.post(
            "/api/auth/login",
            json={"email": "ivan@example.com", "password": "secret123"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "ivan@example.com"
        assert "password_hash" not in data["user"]
        stored = next(iter(user_repo.users.values()))
        assert token_service.decode_access_token(data["access_token"]) == stored.id

    async def test_login_wrong_password_unauthorized(self, client):
        """Неверный пароль — 401."""
        await _register(client)

        response = await client.post(
            "/api/auth/login",
            json={"email": "ivan@example.com", "password": "wrongpass"},
        )

        assert response.status_code == 401

    async def test_login_unknown_email_same_detail(self, client):
        """Неизвестный email и неверный пароль — одинаковый detail."""
        await _register(client)

        unknown = await client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "secret123"},
        )
        wrong = await client.post(
            "/api/auth/login",
            json={"email": "ivan@example.com", "password": "wrongpass"},
        )

        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json()["detail"] == wrong.json()["detail"]

    async def test_login_user_without_password_hash(self, client, user_repo):
        """Пользователь без password_hash (telegram) — 401, не 500."""
        user_repo.users[uuid4()] = User(
            name="Телеграм", telegram_id=123456789, email="tg@example.com"
        )

        response = await client.post(
            "/api/auth/login",
            json={"email": "tg@example.com", "password": "secret123"},
        )

        assert response.status_code == 401


class TestMe:
    """GET /api/auth/me."""

    async def test_me_with_token(
        self, client, token_service, user_repo
    ):
        """С валидным токеном — 200, профиль без password_hash."""
        await _register(client)
        stored = next(iter(user_repo.users.values()))

        response = await client.get(
            "/api/auth/me",
            headers={
                "Authorization": (
                    f"Bearer {token_service.create_access_token(stored.id)}"
                )
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(stored.id)
        assert data["name"] == "Иван"
        assert data["email"] == "ivan@example.com"
        assert data["role"] == "OBSERVER"
        assert "telegram_id" in data
        assert "password_hash" not in data

    async def test_me_without_token(self, client):
        """Без заголовка Authorization — 401."""
        response = await client.get("/api/auth/me")

        assert response.status_code == 401

    async def test_me_with_garbage_token(self, client):
        """Мусорный токен — 401."""
        response = await client.get(
            "/api/auth/me", headers={"Authorization": "Bearer garbage"}
        )

        assert response.status_code == 401

    async def test_me_with_token_of_unknown_user(self, client, token_service):
        """Токен валиден, но пользователя нет — 401."""
        response = await client.get(
            "/api/auth/me",
            headers={
                "Authorization": (
                    f"Bearer {token_service.create_access_token(uuid4())}"
                )
            },
        )

        assert response.status_code == 401

    async def test_me_inactive_user(
        self, client, token_service, user_repo, password_hasher
    ):
        """Неактивный пользователь — 401."""
        user = User(
            name="Уволен",
            email="fired@example.com",
            role=UserRole.OBSERVER,
            is_active=False,
            password_hash=password_hasher.hash("secret123"),
        )
        user_repo.users[user.id] = user

        response = await client.get(
            "/api/auth/me",
            headers={
                "Authorization": (
                    f"Bearer {token_service.create_access_token(user.id)}"
                )
            },
        )

        assert response.status_code == 401
