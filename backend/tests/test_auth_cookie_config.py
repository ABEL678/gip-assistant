"""Проверки конфигурации refresh-cookie (fail-fast на старте).

`validate_auth_cookie_config` ловит то, что браузер делает молча: отбрасывает
cookie с `SameSite=None` без `Secure`, не отправляет credentials при
`CORS_ORIGINS=*`, падает на пустом имени cookie.
"""

import pytest

from backend.src.config import get_settings, validate_auth_cookie_config


def test_defaults_are_consistent():
    """Дефолты (.env dev): cookie валидна, Max-Age = сроку refresh-токена."""
    settings = get_settings()
    validate_auth_cookie_config(
        settings.AUTH_REFRESH_COOKIE_NAME,
        settings.refresh_cookie_samesite,
        settings.refresh_cookie_secure,
        settings.cors_origins_list,
    )
    assert settings.AUTH_REFRESH_COOKIE_NAME
    assert settings.refresh_cookie_samesite in {"lax", "strict", "none"}
    assert settings.refresh_cookie_max_age == (
        settings.JWT_REFRESH_EXPIRE_DAYS * 24 * 60 * 60
    )
    assert settings.AUTH_REFRESH_COOKIE_PATH.startswith("/api/auth")


def test_samesite_none_requires_secure():
    """SameSite=None без Secure — ошибка старта (браузер отбросит cookie)."""
    with pytest.raises(RuntimeError, match="SameSite=None"):
        validate_auth_cookie_config("gip_refresh", "none", False, ["http://x"])


def test_samesite_none_with_secure_allowed():
    """SameSite=None + Secure (разделение origin'ов) — допустимо."""
    validate_auth_cookie_config("gip_refresh", "none", True, ["http://x"])


def test_unknown_samesite_rejected():
    """Опечатка в SameSite — ошибка старта, а не тихий дефолт."""
    with pytest.raises(RuntimeError, match="AUTH_REFRESH_COOKIE_SAMESITE"):
        validate_auth_cookie_config("gip_refresh", "laks", False, ["http://x"])


def test_wildcard_cors_rejected():
    """CORS_ORIGINS=* несовместим с credentials для cookie."""
    with pytest.raises(RuntimeError, match=r"'\*'"):
        validate_auth_cookie_config("gip_refresh", "lax", True, ["*"])


def test_empty_cookie_name_rejected():
    """Пустое имя cookie — ошибка старта."""
    with pytest.raises(RuntimeError, match="AUTH_REFRESH_COOKIE_NAME"):
        validate_auth_cookie_config(" ", "lax", True, ["http://x"])


def test_secure_follows_env_when_unset(monkeypatch):
    """Secure по окружению: prod → True, dev → False, явное значение сильнее."""
    from backend.src.config.settings import Settings

    dev = Settings(APP_ENV="dev", AUTH_REFRESH_COOKIE_SECURE=None)
    prod = Settings(APP_ENV="prod", AUTH_REFRESH_COOKIE_SECURE=None)
    forced = Settings(APP_ENV="prod", AUTH_REFRESH_COOKIE_SECURE=False)

    assert dev.refresh_cookie_secure is False
    assert prod.refresh_cookie_secure is True
    assert forced.refresh_cookie_secure is False
