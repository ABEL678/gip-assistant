"""Refresh-токен в httpOnly-cookie — единственная точка записи/чтения.

Задача «Refresh в httpOnly-cookie» (TASKS.md §3): refresh больше не отдаётся
телом ответа (XSS читает его из localStorage), а живёт в cookie, недоступной
JS. Здесь собрана вся работа с атрибутами, чтобы роуты не дублировали их и
чтобы атрибуты нельзя было задать по-разному в login/refresh/logout:

- `HttpOnly` — JS не читает значение (снимает остаточный XSS-риск);
- `Secure` — по окружению (`AUTH_REFRESH_COOKIE_SECURE`, авто при APP_ENV=prod);
- `SameSite` — по фактической топологии (`AUTH_REFRESH_COOKIE_SAMESITE`),
  значение проверяется на старте в `validate_auth_cookie_config`;
- `Path` — только auth-роутер (`/api/auth`): refresh уходит на refresh/logout
  и не прикладывается к остальным запросам API;
- `Max-Age` — срок жизни refresh-токена (`JWT_REFRESH_EXPIRE_DAYS`), чтобы
  cookie и запись в БД истекали одновременно.
"""

from fastapi import Request, Response

from backend.src.config import Settings


def cookie_name(app_settings: Settings) -> str:
    """Имя refresh-cookie из настроек."""
    return app_settings.AUTH_REFRESH_COOKIE_NAME


def set_refresh_cookie(
    response: Response, token: str, app_settings: Settings
) -> None:
    """Выставить refresh-cookie (login и каждый refresh после ротации)."""
    response.set_cookie(
        key=app_settings.AUTH_REFRESH_COOKIE_NAME,
        value=token,
        max_age=app_settings.refresh_cookie_max_age,
        path=app_settings.AUTH_REFRESH_COOKIE_PATH,
        domain=app_settings.AUTH_REFRESH_COOKIE_DOMAIN or None,
        secure=app_settings.refresh_cookie_secure,
        httponly=True,
        samesite=app_settings.refresh_cookie_samesite,
    )


def clear_refresh_cookie(response: Response, app_settings: Settings) -> None:
    """Погасить refresh-cookie (logout): Max-Age=0, тот же Path/Domain.

    Атрибуты Path/Domain обязаны совпадать с выставлявшими: иначе браузер
    посчитает это другой cookie и оставит рабочую.
    """
    response.delete_cookie(
        key=app_settings.AUTH_REFRESH_COOKIE_NAME,
        path=app_settings.AUTH_REFRESH_COOKIE_PATH,
        domain=app_settings.AUTH_REFRESH_COOKIE_DOMAIN or None,
        secure=app_settings.refresh_cookie_secure,
        httponly=True,
        samesite=app_settings.refresh_cookie_samesite,
    )


def read_refresh_cookie(
    request: Request, app_settings: Settings
) -> str | None:
    """Прочитать refresh-токен из cookie (None — cookie нет)."""
    return request.cookies.get(app_settings.AUTH_REFRESH_COOKIE_NAME)
