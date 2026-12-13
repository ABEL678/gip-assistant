"""Тесты cross-origin режима refresh-cookie (решение владельца «делай правильно»).

Проверяется то, что раньше было невозможно: фронт и API на **разных** сайтах.
До этого шага при такой топологии приложение падало на старте (`RuntimeError`,
F-1 из `docs/audit/2026-12-15-gip-refresh-httponly.md`), а вариант
`SameSite=None` не был поддержан по существу: cookie доезжала, но ничто не
мешало чужому сайту дёргать `refresh`/`logout` (CSRF на cookie без SameSite).

Что должно выполняться (и проверяется здесь):

1. `SameSite=None` + `Secure` — рабочий режим: cookie выставляется с
   `Secure; SameSite=None`, `refresh` с разрешённого `Origin` возвращает
   access и ротирует cookie; preflight (`OPTIONS`) отвечает
   `Access-Control-Allow-Origin: <origin>` и `Allow-Credentials: true`.
2. Чужой `Origin` на `refresh`/`logout` → 403 (CSRF-защита вместо SameSite).
3. `SameSite=None` без `Secure` → старт падает (громко, как и раньше).
4. Один сайт (`SameSite=Lax`) — поведение прежнее: `refresh` работает без
   `Origin` заголовка и без CSRF-проверки.
5. Разные сайты при `SameSite != none` — по-прежнему громкий отказ старта.

CORS-проводка берётся из продакшн-функции `configure_cors`, а не пишется в
тесте заново: иначе проверялась бы копия настроек, а не политика приложения.
"""

from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.auth_cookies import cookie_name
from backend.src.adapters.api.cors import configure_cors
from backend.src.adapters.security.argon2_password_hasher import (
    Argon2PasswordHasher,
)
from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.config import Settings, validate_auth_cookie_config
from backend.src.domain.entities.user import User

TEST_SECRET = "test-secret"
PASSWORD = "secret123"
FRONT_ORIGIN = "https://app.example.ru"
API_ORIGIN = "https://api.other.ru"
FOREIGN_ORIGIN = "https://evil.example.com"


class _UserRepo:
    def __init__(self, user: User) -> None:
        self.user = user

    async def get_by_id(self, user_id: UUID):
        return self.user if user_id == self.user.id else None

    async def get_by_email(self, email: str):
        return self.user if email == self.user.email else None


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


def _cross_origin_settings(**overrides) -> Settings:
    """Настройки «фронт и API на разных сайтах», SameSite=None + Secure."""
    values = {
        "APP_ENV": "prod",
        "CORS_ORIGINS": FRONT_ORIGIN,
        "AUTH_REFRESH_COOKIE_SAMESITE": "none",
        "AUTH_REFRESH_COOKIE_SECURE": True,
        "AUTH_API_PUBLIC_BASE_URL": API_ORIGIN,
        "AUTH_REFRESH_COOKIE_DOMAIN": "",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def user() -> User:
    return User(
        id=uuid4(),
        name="Test",
        email="t@example.com",
        password_hash=Argon2PasswordHasher().hash(PASSWORD),
    )


def _build_client(app_settings: Settings, user: User) -> httpx.AsyncClient:
    """AsyncClient на app с прод-проводкой CORS и подменой зависимостей."""
    from backend.src.adapters.api.dependencies import (
        get_app_settings,
        get_revoked_token_repo,
        get_token_service,
        get_user_repo,
    )
    from backend.src.adapters.api.routes.auth import router as auth_router

    app = FastAPI()
    configure_cors(app, app_settings)
    app.include_router(auth_router)
    tokens = JoseTokenService(secret=TEST_SECRET, alg="HS256", expire_minutes=15)
    revoked = _RevokedRepo()
    app.dependency_overrides[get_token_service] = lambda: tokens
    app.dependency_overrides[get_user_repo] = lambda: _UserRepo(user)
    app.dependency_overrides[get_revoked_token_repo] = lambda: revoked
    app.dependency_overrides[get_app_settings] = lambda: app_settings
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=API_ORIGIN
    )


async def _login(client: httpx.AsyncClient) -> str:
    """Войти и вернуть значение refresh-cookie из `Set-Cookie`."""
    response = await client.post(
        "/api/auth/login",
        json={"email": "t@example.com", "password": PASSWORD},
        headers={"Origin": FRONT_ORIGIN},
    )
    assert response.status_code == 200, response.text
    raw = response.headers.get("set-cookie", "")
    assert raw, "login не выставил refresh-cookie"
    return raw


def _cookie_header(set_cookie: str, app_settings: Settings) -> str:
    """Собрать заголовок Cookie из Set-Cookie (джар httpx не используем)."""
    name = cookie_name(app_settings)
    value = set_cookie.split(f"{name}=", 1)[1].split(";", 1)[0]
    return f"{name}={value}"


class TestCrossOriginCookieMode:
    """SameSite=None + Secure: cookie реально доезжает и ротируется."""

    async def test_login_sets_secure_none_cookie(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

        assert "HttpOnly" in set_cookie
        assert "Secure" in set_cookie
        assert "SameSite=none" in set_cookie

    async def test_refresh_from_allowed_origin_rotates_cookie(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)
            first_cookie = _cookie_header(set_cookie, app_settings)

            response = await client.post(
                "/api/auth/refresh",
                headers={
                    "Origin": FRONT_ORIGIN,
                    "Cookie": first_cookie,
                },
            )

        assert response.status_code == 200, response.text
        assert response.json()["access_token"]
        assert "refresh_token" not in response.json()
        rotated = response.headers.get("set-cookie", "")
        assert "Secure" in rotated and "SameSite=none" in rotated
        # Cookie ротирована: значение другое.
        assert _cookie_header(rotated, app_settings) != first_cookie

    async def test_preflight_allows_credentials_from_front_origin(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            response = await client.options(
                "/api/auth/refresh",
                headers={
                    "Origin": FRONT_ORIGIN,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )

        assert response.status_code == 200, response.text
        assert response.headers["access-control-allow-origin"] == FRONT_ORIGIN
        assert response.headers["access-control-allow-credentials"] == "true"

    async def test_preflight_rejects_foreign_origin(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            response = await client.options(
                "/api/auth/refresh",
                headers={
                    "Origin": FOREIGN_ORIGIN,
                    "Access-Control-Request-Method": "POST",
                },
            )

        # Чужой origin не получает разрешающих заголовков: браузер не пошлёт
        # сам запрос, а cookie до него не дойдёт.
        assert "access-control-allow-origin" not in response.headers


class TestCrossOriginCsrf:
    """При SameSite=None cookie не защищает — проверяется Origin."""

    async def test_refresh_foreign_origin_denied(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

            response = await client.post(
                "/api/auth/refresh",
                headers={
                    "Origin": FOREIGN_ORIGIN,
                    "Cookie": _cookie_header(set_cookie, app_settings),
                },
            )

        assert response.status_code == 403, response.text
        # Живая cookie не тронута: отказ не должен ротировать сессию.
        assert "set-cookie" not in response.headers

    async def test_logout_foreign_origin_denied(self, user):
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

            response = await client.post(
                "/api/auth/logout",
                headers={
                    "Origin": FOREIGN_ORIGIN,
                    "Cookie": _cookie_header(set_cookie, app_settings),
                },
            )

        assert response.status_code == 403, response.text
        assert "set-cookie" not in response.headers

    async def test_missing_origin_and_sec_fetch_denied(self, user):
        """Без Origin и Sec-Fetch-Site запрос отклоняется (fail-closed)."""
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

            response = await client.post(
                "/api/auth/refresh",
                headers={"Cookie": _cookie_header(set_cookie, app_settings)},
            )

        assert response.status_code == 403, response.text

    async def test_sec_fetch_site_same_origin_allowed(self, user):
        """Свой сайт подтверждается `Sec-Fetch-Site: same-origin`."""
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

            response = await client.post(
                "/api/auth/refresh",
                headers={
                    "Sec-Fetch-Site": "same-origin",
                    "Cookie": _cookie_header(set_cookie, app_settings),
                },
            )

        assert response.status_code == 200, response.text

    async def test_sec_fetch_site_same_site_denied(self, user):
        """`same-site` (соседний поддомен) не доверяется — аудит M-2.

        Поддомен — другой origin, которого нет в `CORS_ORIGINS`; при
        `SameSite=None` его cookie тоже уходит, поэтому пускаем только
        `same-origin`/`none`, а поддомен — через явный `Origin`.
        """
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)

            response = await client.post(
                "/api/auth/refresh",
                headers={
                    "Sec-Fetch-Site": "same-site",
                    "Cookie": _cookie_header(set_cookie, app_settings),
                },
            )

        assert response.status_code == 403, response.text
        assert "set-cookie" not in response.headers

    async def test_login_foreign_origin_denied(self, user):
        """Login-CSRF закрыт: чужой сайт не залогинит жертву (аудит M-1)."""
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            response = await client.post(
                "/api/auth/login",
                json={"email": "t@example.com", "password": PASSWORD},
                headers={"Origin": FOREIGN_ORIGIN},
            )

        assert response.status_code == 403, response.text
        # Сессия не выставлена: cookie от чужого сайта не появляется.
        assert "set-cookie" not in response.headers

    async def test_login_without_origin_denied(self, user):
        """Ни Origin, ни Sec-Fetch-Site на логине — тоже отказ (fail-closed)."""
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            response = await client.post(
                "/api/auth/login",
                json={"email": "t@example.com", "password": PASSWORD},
            )

        assert response.status_code == 403, response.text

    async def test_register_foreign_origin_denied(self, user):
        """Регистрация с чужого origin отклоняется до создания учётки (M-1)."""
        app_settings = _cross_origin_settings()
        async with _build_client(app_settings, user) as client:
            response = await client.post(
                "/api/auth/register",
                json={
                    "name": "Attacker",
                    "email": "attacker@example.com",
                    "password": PASSWORD,
                },
                headers={"Origin": FOREIGN_ORIGIN},
            )

        assert response.status_code == 403, response.text

    async def test_same_site_mode_skips_csrf_check(self, user):
        """SameSite=Lax: cookie и так не уходит с чужого сайта, проверки нет."""
        app_settings = _cross_origin_settings(
            APP_ENV="dev",
            AUTH_REFRESH_COOKIE_SAMESITE="lax",
            AUTH_REFRESH_COOKIE_SECURE=False,
            AUTH_API_PUBLIC_BASE_URL="",
        )
        async with _build_client(app_settings, user) as client:
            set_cookie = await _login(client)
            # Ни Origin, ни Sec-Fetch-Site: поведение до этого шага сохранено.
            response = await client.post(
                "/api/auth/refresh",
                headers={"Cookie": _cookie_header(set_cookie, app_settings)},
            )

        assert response.status_code == 200, response.text


class TestStartupValidation:
    """Fail-fast на старте: конфигурация, которая молча не работает."""

    def test_same_site_none_without_secure_fails(self):
        with pytest.raises(RuntimeError, match="SameSite=None"):
            validate_auth_cookie_config(
                cookie_name="gip_refresh",
                samesite="none",
                secure=False,
                cors_origins=[FRONT_ORIGIN],
                api_base_url=API_ORIGIN,
            )

    def test_cross_site_with_lax_fails(self):
        """F-1 сохранён: разные сайты при SameSite != none — громкий отказ."""
        with pytest.raises(RuntimeError, match="разных сайтах"):
            validate_auth_cookie_config(
                cookie_name="gip_refresh",
                samesite="lax",
                secure=True,
                cors_origins=[FRONT_ORIGIN],
                api_base_url=API_ORIGIN,
            )

    def test_cross_site_with_none_and_secure_passes(self):
        validate_auth_cookie_config(
            cookie_name="gip_refresh",
            samesite="none",
            secure=True,
            cors_origins=[FRONT_ORIGIN],
            api_base_url=API_ORIGIN,
        )

    def test_same_site_topology_with_lax_passes(self):
        validate_auth_cookie_config(
            cookie_name="gip_refresh",
            samesite="lax",
            secure=True,
            cors_origins=["https://app.example.ru"],
            api_base_url="https://api.example.ru",
        )

    def test_same_site_none_without_origins_fails(self):
        """SameSite=None без белого списка — CSRF-проверять нечем."""
        with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
            validate_auth_cookie_config(
                cookie_name="gip_refresh",
                samesite="none",
                secure=True,
                cors_origins=[],
                api_base_url=API_ORIGIN,
            )

    def test_wildcard_origin_rejected(self):
        with pytest.raises(RuntimeError, match=r"'\*'"):
            validate_auth_cookie_config(
                cookie_name="gip_refresh",
                samesite="lax",
                secure=False,
                cors_origins=["*"],
                api_base_url="",
            )
