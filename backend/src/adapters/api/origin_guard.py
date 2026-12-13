"""CSRF-защита cookie-эндпоинтов при кросс-origin (`SameSite=None`).

Почему это нужно. `SameSite` — единственная встроенная защита cookie от
cross-site запросов, но при `SameSite=None` её нет по определению: браузер
приложит refresh-cookie к запросу с любого сайта, а значит чужой сайт может
дёрнуть `POST /api/auth/refresh` (получив свежий access-токен в теле чужого
ответа — это read-защищено CORS) и, что важнее, `POST /api/auth/logout`
(разлогинить пользователя) или ротировать его refresh, оставив его без
сессии. Защита переносится на проверку источника запроса.

Отдельно — **login-CSRF** (аудит M-1): без проверки источника чужой сайт мог
бы залогинить жертву под своей учётной записью (`POST /api/auth/login` с
cookie-побочкой в виде `Set-Cookie`), а дальше жертва работала бы в чужой
сессии. Поэтому проверка стоит и на `login`/`register`, хотя там нет
cookie-входа: она одинаково закрывает «вход по чужой воле».

Правило (решение владельца «делай правильно»):

- при `SameSite=Lax/Strict` проверка не нужна и не выполняется: браузер сам
  не прикладывает cookie к кросс-сайтовому XHR, а лишняя проверка ломала бы
  легитимные клиенты (curl, интеграционные тесты, MCP-шлюз);
- при `SameSite=None` запрос без подтверждённого источника **отклоняется**
  (fail-closed): источники — заголовок `Origin` (сравнение с белым списком
  `CORS_ORIGINS`, нормализованное) либо `Sec-Fetch-Site` со значением
  `same-origin`/`none` (браузер ставит их сам, JS подделать не может).
  `same-site` **не** доверяется (аудит M-2): это соседний поддомен — другой
  origin, которого нет в белом списке, и при `SameSite=None` его cookie тоже
  уходит. Ни `Referer`, ни `Origin: null` доверия не заслуживают.

Нормализация origin'а нужна потому, что `Origin` не содержит пути и
приходит без завершающего `/`, а `CORS_ORIGINS` в `.env` люди пишут по
разному (`http://localhost:5173/`).
"""

from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

from backend.src.config import Settings

#: Значения `Sec-Fetch-Site`, при которых запрос не является кросс-сайтовым.
#: `none` — пользователь набрал адрес сам, `same-origin` — тот же origin.
#: `same-site` сюда **не** входит (аудит M-2): это соседний поддомен, то есть
#: другой origin, которого нет в белом списке `CORS_ORIGINS`; пускать его —
#: значит отдавать cookie-эндпоинты любому поддомену домена (в т.ч. чужому
#: сервису на `*.example.com`). Кому такой поддомен нужен — добавляет его в
#: `CORS_ORIGINS` явно, и он проходит по ветке `Origin`.
_TRUSTED_SEC_FETCH_SITE = frozenset({"same-origin", "none"})

_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_origin(value: str) -> str:
    """Привести origin к виду `scheme://host[:port]` (без пути и `/` в конце).

    Не-URL значения возвращаются как есть (в нижнем регистре, без `/`):
    такие записи отсекает стартовая проверка `validate_auth_cookie_config`,
    а здесь важно не упасть на кривой настройке.
    """
    raw = value.strip()
    parts = urlsplit(raw)
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    if not scheme or not host:
        return raw.rstrip("/").lower()
    try:
        port = parts.port
    except ValueError:  # нечисловой порт в настройке
        return raw.rstrip("/").lower()
    if port is None or port == _DEFAULT_PORTS.get(scheme):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def allowed_origins(app_settings: Settings) -> frozenset[str]:
    """Белый список origin'ов фронта в нормализованном виде."""
    return frozenset(
        normalize_origin(origin) for origin in app_settings.cors_origins_list
    )


def ensure_trusted_origin(request: Request, app_settings: Settings) -> None:
    """Отклонить cross-site запрос к auth-эндпоинту (403).

    Проверка включается только при `SameSite=None`: при `Lax/Strict` cookie
    и так не уходит с чужого сайта, а проверка лишь ломала бы не-браузерных
    клиентов.

    Raises:
        HTTPException: 403, если источник запроса не подтверждён.
    """
    if app_settings.refresh_cookie_samesite != "none":
        return

    origin = (request.headers.get("origin") or "").strip()
    if origin:
        if normalize_origin(origin) in allowed_origins(app_settings):
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Запрос с недопустимого origin",
        )

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site in _TRUSTED_SEC_FETCH_SITE:
        return

    # Ни Origin, ни доверенного Sec-Fetch-Site: браузер этого не делает,
    # значит запрос пришёл не из разрешённого фронта (или это подделка).
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Источник запроса не подтверждён",
    )
