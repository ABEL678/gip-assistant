"""Проверки конфигурации refresh-cookie (fail-fast на старте).

`validate_auth_cookie_config` ловит то, что браузер делает молча: отбрасывает
cookie с `SameSite=None` без `Secure`, не отправляет credentials при
`CORS_ORIGINS=*`, падает на пустом имени cookie.
"""

import pytest

from backend.src.config import (
    get_settings,
    site_of,
    validate_auth_cookie_config,
)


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


# --- F-1: топология «фронт ↔ API» на старте -------------------------------


def test_site_of_ignores_port_and_subdomains():
    """«Site» = схема + регистрируемый домен: порт и поддомены не важны."""
    assert site_of("http://localhost:5173") == ("http", "localhost")
    assert site_of("http://localhost:8000") == ("http", "localhost")
    assert site_of("https://app.example.ru") == ("https", "example.ru")
    assert site_of("https://api.example.ru/api") == ("https", "example.ru")
    assert site_of("https://app.example.co.uk") == ("https", "example.co.uk")
    assert site_of("https://api.other.ru") != site_of("https://app.example.ru")
    assert site_of("") is None
    assert site_of("api.example.ru") is None  # нет схемы — топологию не узнать


def test_cross_site_with_lax_is_fail_fast():
    """F-1: фронт и API на разных site при SameSite=lax — отказ старта.

    Это именно тихая неработоспособность: cookie сохранится, но не поедет
    с кросс-сайтового XHR, и refresh будет молча давать 401.
    """
    with pytest.raises(RuntimeError, match="разных сайтах"):
        validate_auth_cookie_config(
            "gip_refresh",
            "lax",
            True,
            ["https://app.example.ru"],
            "https://api.other.ru",
        )


def test_same_site_subdomains_with_lax_allowed():
    """Фронт и API на поддоменах одного site — SameSite=lax корректен."""
    validate_auth_cookie_config(
        "gip_refresh",
        "lax",
        True,
        ["https://app.example.ru", "https://www.example.ru"],
        "https://api.example.ru",
    )


def test_cross_site_with_none_and_secure_allowed():
    """Кросс-сайт допустим только при SameSite=None + Secure."""
    validate_auth_cookie_config(
        "gip_refresh",
        "none",
        True,
        ["https://app.example.ru"],
        "https://api.other.ru",
    )


def test_cross_site_without_api_base_url_not_checked():
    """Пустой AUTH_API_PUBLIC_BASE_URL = «API на том же origin» — проверять нечего."""
    validate_auth_cookie_config(
        "gip_refresh", "lax", True, ["https://app.example.ru"], ""
    )


def test_api_base_url_without_scheme_is_fail_fast():
    """Опечатка в адресе API (без схемы) не должна отключать проверку молча."""
    with pytest.raises(RuntimeError, match="AUTH_API_PUBLIC_BASE_URL"):
        validate_auth_cookie_config(
            "gip_refresh",
            "lax",
            True,
            ["https://app.example.ru"],
            "api.example.ru",
        )


def test_defaults_topology_is_consistent():
    """Дефолты (.env dev, один origin) проходят проверку топологии."""
    settings = get_settings()
    validate_auth_cookie_config(
        settings.AUTH_REFRESH_COOKIE_NAME,
        settings.refresh_cookie_samesite,
        settings.refresh_cookie_secure,
        settings.cors_origins_list,
        settings.AUTH_API_PUBLIC_BASE_URL,
    )
