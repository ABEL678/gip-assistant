"""Роут-тесты /api/auth/refresh и /logout (шаг 6.1)."""

from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.domain.entities.user import User

TEST_SECRET = "test-secret"


class _UserRepo:
    def __init__(self, user: User) -> None:
        self.user = user

    async def get_by_id(self, user_id: UUID):
        return self.user if user_id == self.user.id else None


class _RevokedRepo:
    def __init__(self) -> None:
        self.jtis: set[UUID] = set()

    async def revoke_if_absent(
        self, jti, user_id, token_type, expires_at, reason=None
    ) -> bool:
        if jti in self.jtis:
            return False
        self.jtis.add(jti)
        return True

    async def is_revoked(self, jti: UUID) -> bool:
        return jti in self.jtis

    async def delete_expired(self, now: datetime) -> int:
        return 0


@pytest.fixture
def user() -> User:
    return User(id=uuid4(), name="Test", email="t@example.com")


@pytest.fixture
def tokens() -> JoseTokenService:
    return JoseTokenService(secret=TEST_SECRET, expire_minutes=15)


@pytest.fixture
async def client(user, tokens):
    from backend.src.adapters.api.dependencies import (
        get_revoked_token_repo,
        get_token_service,
        get_user_repo,
    )
    from backend.src.adapters.api.routes.auth import router as auth_router

    revoked = _RevokedRepo()
    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_token_service] = lambda: tokens
    app.dependency_overrides[get_user_repo] = lambda: _UserRepo(user)
    app.dependency_overrides[get_revoked_token_repo] = lambda: revoked

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


@pytest.mark.asyncio
async def test_refresh_rotates_and_rejects_replay(client, tokens, user):
    token = tokens.create_refresh_token(user.id)

    first = await client.post("/api/auth/refresh", json={"refresh_token": token})
    assert first.status_code == 200, first.text
    assert first.json()["refresh_token"] != token
    assert first.json()["access_token"]

    replay = await client.post("/api/auth/refresh", json={"refresh_token": token})
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh(client, tokens, user):
    token = tokens.create_refresh_token(user.id)

    assert (
        await client.post("/api/auth/logout", json={"refresh_token": token})
    ).status_code == 204
    assert (
        await client.post(
            "/api/auth/refresh", json={"refresh_token": token}
        )
    ).status_code == 401


@pytest.mark.asyncio
async def test_refresh_invalid_token_401(client):
    response = await client.post(
        "/api/auth/refresh", json={"refresh_token": "garbage"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Требуется повторный вход"


@pytest.mark.asyncio
async def test_logout_invalid_token_still_204(client):
    response = await client.post(
        "/api/auth/logout", json={"refresh_token": "garbage"}
    )
    assert response.status_code == 204
