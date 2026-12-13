"""Роут-тесты refresh/logout в режиме httpOnly-cookie.

Проверяются инварианты задачи «Refresh в httpOnly-cookie»:
- refresh-токена нет в теле ответа ни одного auth-роута;
- cookie выставляется с HttpOnly/Secure/SameSite/Path/Max-Age;
- /refresh читает cookie (тела нет) и ротирует токен;
- старый токен после ротации недействителен (повторное использование → 401);
- logout гасит и cookie, и серверную запись.

Cookie передаётся заголовком `Cookie`, а не cookie-джаром httpx: джар
применяет политику домена/пути и молча не отправил бы cookie с Path
`/api/auth` на тестовый хост — тест проверял бы поведение джара, а не API.
"""

from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.auth_cookies import cookie_name
from backend.src.adapters.security.argon2_password_hasher import (
    Argon2PasswordHasher,
)
from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.config import get_settings
from backend.src.domain.entities.user import User

TEST_SECRET = "test-secret"
PASSWORD = "secret123"


class _UserRepo:
    def __init__(self, user: User) -> None:
        self.user = user

    async def get_by_id(self, user_id: UUID):
        return self.user if user_id == self.user.id else None

    async def get_by_email(self, email: str):
        return self.user if email == self.user.email else None


class _RevokedRepo:
    """Серверные записи погашенных refresh (аналог таблицы `revoked_tokens`)."""

    def __init__(self) -> None:
        self.jtis: set[UUID] = set()
        #: Тест F-3: имитация недоступной СУБД при ревокации.
        self.fail = False

    async def revoke_if_absent(
        self, jti, user_id, token_type, expires_at, reason=None
    ) -> bool:
        if self.fail:
            raise RuntimeError("СУБД недоступна")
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
    return User(
        id=uuid4(),
        name="Test",
        email="t@example.com",
        password_hash=Argon2PasswordHasher().hash(PASSWORD),
    )


@pytest.fixture
def tokens() -> JoseTokenService:
    return JoseTokenService(secret=TEST_SECRET, expire_minutes=15)


@pytest.fixture
def revoked() -> _RevokedRepo:
    return _RevokedRepo()


@pytest.fixture
def make_client(user, tokens, revoked):
    """Фабрика AsyncClient: один app на тест, отдельный клиент на «браузер»."""
    from backend.src.adapters.api.dependencies import (
        get_revoked_token_repo,
        get_token_service,
        get_user_repo,
    )
    from backend.src.adapters.api.routes.auth import router as auth_router

    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_token_service] = lambda: tokens
    app.dependency_overrides[get_user_repo] = lambda: _UserRepo(user)
    app.dependency_overrides[get_revoked_token_repo] = lambda: revoked
    transport = httpx.ASGITransport(app=app)

    def _factory() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://test")

    return _factory


def _set_cookie_header(response: httpx.Response) -> str:
    """Заголовок Set-Cookie: носитель refresh-токена (регистр JWT значим)."""
    values = response.headers.get_list("set-cookie")
    assert values, "ожидался Set-Cookie с refresh-токеном"
    return values[0]


def _cookie_value(header: str) -> str:
    """Значение cookie из заголовка Set-Cookie."""
    first = header.split(";")[0]
    return first.split("=", 1)[1]


def _with_cookie(token: str) -> dict[str, str]:
    """Заголовок Cookie с refresh-токеном (как его пришлёт браузер)."""
    return {"cookie": f"{cookie_name(get_settings())}={token}"}


def _assert_cookie_attributes(header: str) -> None:
    """Атрибуты refresh-cookie берутся из настроек, а не хардкодятся."""
    settings = get_settings()
    header = header.lower()  # атрибуты регистронезависимы, значение JWT — нет
    assert f"{cookie_name(settings).lower()}=" in header
    assert "httponly" in header
    assert f"path={settings.AUTH_REFRESH_COOKIE_PATH.lower()}" in header
    assert f"max-age={settings.refresh_cookie_max_age}" in header
    assert f"samesite={settings.refresh_cookie_samesite}" in header
    if settings.refresh_cookie_secure:
        assert "secure" in header


@pytest.mark.asyncio
async def test_login_sets_httponly_cookie_and_no_refresh_in_body(
    make_client, user
):
    """Login: refresh только в cookie с атрибутами, в JSON его нет."""
    async with make_client() as client:
        response = await client.post(
            "/api/auth/login",
            json={"email": user.email, "password": PASSWORD},
        )

    assert response.status_code == 200, response.text
    header = _set_cookie_header(response)
    _assert_cookie_attributes(header)
    assert _cookie_value(header)

    body = response.json()
    assert "refresh_token" not in body
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == user.email


@pytest.mark.asyncio
async def test_login_wrong_password_sets_no_cookie(make_client, user):
    """Неудачный вход cookie не выставляет (иначе осталась бы старая)."""
    async with make_client() as client:
        response = await client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "wrong-password"},
        )

    assert response.status_code == 401
    assert response.headers.get_list("set-cookie") == []


@pytest.mark.asyncio
async def test_refresh_uses_cookie_without_body(make_client, tokens, user):
    """Refresh без тела: читает cookie, в теле ответа только access."""
    async with make_client() as client:
        response = await client.post(
            "/api/auth/refresh",
            headers=_with_cookie(tokens.create_refresh_token(user.id)),
        )

    assert response.status_code == 200, response.text
    _assert_cookie_attributes(_set_cookie_header(response))
    body = response.json()
    assert "refresh_token" not in body
    assert body["access_token"]
    assert body["user"]["email"] == user.email


@pytest.mark.asyncio
async def test_refresh_rotates_and_old_token_rejected(
    make_client, tokens, user
):
    """Ротация: после обмена старый токен недействителен (401)."""
    token = tokens.create_refresh_token(user.id)

    async with make_client() as client:
        first = await client.post(
            "/api/auth/refresh", headers=_with_cookie(token)
        )
        assert first.status_code == 200, first.text
        rotated = _cookie_value(_set_cookie_header(first))
        assert rotated and rotated != token

        # Новый токен работает — ротация выдала именно его.
        second = await client.post(
            "/api/auth/refresh", headers=_with_cookie(rotated)
        )
        assert second.status_code == 200, second.text

        # Старый после ротации — 401.
        replay = await client.post(
            "/api/auth/refresh", headers=_with_cookie(token)
        )
        assert replay.status_code == 401
        assert replay.json()["detail"] == "Требуется повторный вход"


@pytest.mark.asyncio
async def test_refresh_without_cookie_401(make_client):
    """Нет cookie — 401: тело запроса refresh не принимает."""
    async with make_client() as client:
        response = await client.post("/api/auth/refresh")

    assert response.status_code == 401
    assert response.json()["detail"] == "Требуется повторный вход"


@pytest.mark.asyncio
async def test_refresh_ignores_body_token(make_client, tokens, user):
    """Токен из тела игнорируется: без cookie — 401 даже с валидным токеном."""
    token = tokens.create_refresh_token(user.id)

    async with make_client() as client:
        response = await client.post(
            "/api/auth/refresh", json={"refresh_token": token}
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_refresh_invalid_cookie_401(make_client):
    """Мусор в cookie — 401."""
    async with make_client() as client:
        response = await client.post(
            "/api/auth/refresh", headers=_with_cookie("garbage")
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_clears_cookie_and_revokes(
    make_client, tokens, user, revoked
):
    """Logout: cookie погашена (Max-Age=0) и запись refresh ревокирована."""
    token = tokens.create_refresh_token(user.id)
    claims = tokens.decode_refresh_token(token)

    async with make_client() as client:
        response = await client.post("/api/auth/logout", headers=_with_cookie(token))

        assert response.status_code == 204
        header = _set_cookie_header(response).lower()
        assert f"{cookie_name(get_settings()).lower()}=" in header
        assert "max-age=0" in header

        assert claims.jti in revoked.jtis

        # Серверная запись погашена: токен не работает, даже если cookie вернули.
        replay = await client.post(
            "/api/auth/refresh", headers=_with_cookie(token)
        )

    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_logout_without_cookie_still_204(make_client):
    """Logout без cookie — 204, cookie всё равно гасится (идемпотентно)."""
    async with make_client() as client:
        response = await client.post("/api/auth/logout")

    assert response.status_code == 204
    assert "max-age=0" in _set_cookie_header(response).lower()


@pytest.mark.asyncio
async def test_logout_clears_cookie_when_revoke_fails(
    make_client, tokens, user, revoked, caplog
):
    """F-3: сбой СУБД при ревокации не оставляет клиента с живой cookie.

    Cookie гасится в `finally`; ответ остаётся 204 (фронт локальную сессию к
    этому моменту уже почистил). Возможная живая запись `revoked_tokens`
    фиксируется warning'ом в логе — без значения токена и без jti.
    """
    token = tokens.create_refresh_token(user.id)
    revoked.fail = True

    with caplog.at_level("WARNING"):
        async with make_client() as client:
            response = await client.post(
                "/api/auth/logout", headers=_with_cookie(token)
            )

    assert response.status_code == 204
    assert "max-age=0" in _set_cookie_header(response).lower()
    assert "серверная ревокация refresh не выполнена" in caplog.text
    assert token not in caplog.text


@pytest.mark.asyncio
async def test_refresh_token_never_logged(make_client, caplog):
    """F-8: значение refresh-токена не попадает в лог ни на одном шаге."""
    from backend.src.config import get_settings

    name = cookie_name(get_settings())

    with caplog.at_level("DEBUG"):
        async with make_client() as client:
            login = await client.post(
                "/api/auth/login",
                json={"email": "t@example.com", "password": PASSWORD},
            )
            issued = _cookie_value(_set_cookie_header(login))

            refreshed = await client.post(
                "/api/auth/refresh", headers={"cookie": f"{name}={issued}"}
            )
            rotated = _cookie_value(_set_cookie_header(refreshed))

            await client.post(
                "/api/auth/logout", headers={"cookie": f"{name}={rotated}"}
            )

    assert issued and rotated and issued != rotated
    assert issued not in caplog.text
    assert rotated not in caplog.text

