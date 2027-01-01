"""Настройки приложения. Загружаются из .env в корне репо."""

import ipaddress
import logging
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Корень проекта: settings.py → config/ → src/ → backend/ → gip-assistant/
BASE_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = BASE_DIR / ".env"


class Settings(BaseSettings):
    """Все настройки ГИП-Ассистента."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- App ---
    APP_NAME: str = "GIP-Assistant"
    APP_ENV: str = "dev"
    APP_DEBUG: bool = True

    # --- Database ---
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "gip_assistant"
    DB_USER: str = "gip"
    DB_PASSWORD: str = "gip"

    # --- JWT ---
    JWT_SECRET: str = "change_me"
    JWT_ALG: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 15  # access TTL (шаг 6.1)
    JWT_REFRESH_EXPIRE_DAYS: int = Field(
        default=30, gt=0
    )  # refresh TTL, ротация при каждом refresh

    # --- Refresh в httpOnly-cookie ---
    # Раньше refresh-токен отдавался телом ответа и хранился фронтом в
    # localStorage (XSS читает его скриптом). Теперь он живёт только в
    # httpOnly-cookie, а в JSON ответов его нет.
    AUTH_REFRESH_COOKIE_NAME: str = "gip_refresh"
    # Secure — по окружению, а не жёстко: None = авто (True при APP_ENV=prod).
    # Явное значение в .env стенда переопределяет авто (стенд без TLS).
    AUTH_REFRESH_COOKIE_SECURE: bool | None = None
    # SameSite по фактической топологии: фронт и API отдаются с одного хоста
    # (Vite-прокси в dev, Nginx в prod) → "lax". "none" допустим только
    # вместе с Secure=True (иначе браузер cookie отбрасывает) и нужен лишь
    # при реальном разделении origin'ов — см. записку в _analysis.
    AUTH_REFRESH_COOKIE_SAMESITE: str = "lax"
    # Path ограничен auth-роутером: cookie уходит только на refresh/logout
    # (и login, который её выдаёт), а не на весь API.
    AUTH_REFRESH_COOKIE_PATH: str = "/api/auth"
    # Домен: пусто = host-only (без поддоменов).
    AUTH_REFRESH_COOKIE_DOMAIN: str = ""
    # Публичный адрес API — только для проверки топологии на старте (F-1).
    # Пусто = API отдаётся с того же origin, что и фронт (относительный `/api`
    # через прокси). Если задан и его «site» (схема + регистрируемый домен)
    # отличается от сайтов `CORS_ORIGINS`, то при SameSite != None приложение
    # не стартует: cookie не поедет с кросс-сайтового XHR, и refresh будет
    # молча возвращать 401.
    AUTH_API_PUBLIC_BASE_URL: str = ""

    # --- Auth / Gateway (шаг 4.3) ---
    # HS256-секрет сервисного токена gateway→backend.
    # Пусто = сервисная поверхность /api/agent-gateway выключена (все вызовы → 401).
    GATEWAY_TOKEN_SECRET: str = ""
    # G-B03: обязательные issuer/audience для agent- и service-токенов.
    # Agent-токен выпускается с aud=gip-mcp-gateway (его проверяют и gateway,
    # и backend как forwarded assertion); service-токен — с aud=gip-backend.
    GATEWAY_TOKEN_ISSUER: str = "gip-assistant"
    GATEWAY_AGENT_AUDIENCE: str = "gip-mcp-gateway"
    GATEWAY_SERVICE_AUDIENCE: str = "gip-backend"

    # --- Telegram ---
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_DIGEST_CRON: str = "0 9 * * *"
    TELEGRAM_PROXY: str = ""
    # Шаг 6.1: команды к БД (/link, /status) и digest отключены до сервисного механизма.
    TELEGRAM_BOT_DB_COMMANDS: bool = False

    # --- Email (задача 6.1a «Email-подтверждение») ---
    # Срок жизни ссылки подтверждения. Одноразовость обеспечивает БД.
    EMAIL_VERIFICATION_TOKEN_TTL_HOURS: int = Field(default=24, gt=0)
    # Кулдаун повторной выдачи письма на пользователя (аудит M1): без него
    # любой, зная адрес, гасит живую ссылку владельца и рассылает письма на
    # чужой ящик. 0 — лимит выключен (стенд/тесты).
    EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS: int = Field(default=60, ge=0)
    # Сколько суток хранить протухшие токены (уборка мусора, аудит S6).
    EMAIL_VERIFICATION_TOKEN_RETENTION_DAYS: int = Field(default=30, ge=1)
    # Лимит попыток ввода кода подтверждения (защита от перебора 6 цифр).
    # Исчерпание гасит код: нужен новый запрос письма (TASKS.md §3, решение
    # владельца «вход по коду вместо ссылки»).
    EMAIL_VERIFICATION_MAX_ATTEMPTS: int = Field(default=5, ge=1)
    # Ключ HMAC для хеша кода в БД. Пусто = JWT_SECRET: код состоит из 6 цифр,
    # и от дампа БД его защищает именно секрет, а не энтропия значения.
    EMAIL_VERIFICATION_CODE_SECRET: str = ""
    # База ссылки в письме (прод — gip-assistant.ru). Дефолта нет осознанно
    # (аудит M4): молча уехавший в прод-письмо `localhost` — сломанная ссылка.
    # Значение проверяется на старте, см. `validate_email_config`.
    APP_PUBLIC_BASE_URL: str = ""
    # SMTP-транспорт писем. Пустой SMTP_HOST = транспорт выключен: письмо не
    # уходит, регистрация от этого не падает (в лог — warning без токена).
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""  # только из .env, не логируется
    SMTP_FROM: str = "noreply@gip-assistant.ru"
    SMTP_USE_TLS: bool = True  # STARTTLS (587); неявный TLS (465) не поддержан
    SMTP_TIMEOUT_SECONDS: float = 10.0

    # --- LLM ---
    LLM_ENCRYPTION_KEY: str = ""
    # G-B01 (FR-13/152-ФЗ): внешний вызов LLM допустим только для green и
    # только по https-endpoint из этого перечня хостов (CSV имён хостов без
    # схемы/порта). Пусто = внешние вызовы запрещены (fail-closed).
    LLM_EXTERNAL_ALLOWED_HOSTS: str = ""
    # Хосты «явно локального контура организации» помимо петлевых
    # (localhost/127.0.0.0/8/::1). Пусто = только петлевые адреса.
    LLM_LOCAL_ALLOWED_HOSTS: str = ""
    # G-B02: таблица цен для cost_est (JSON):
    # {"provider/model": {"input_per_1k": "0.10", "output_per_1k": "0.30"}}
    # Пусто = стоимость неизвестна (cost_status=unknown, cost_est=NULL).
    LLM_PRICE_TABLE: str = ""

    # --- Storage (S3 / локальное хранилище файлов, M4) ---
    STORAGE_BACKEND: str = "local"  # "local" | "s3"
    STORAGE_LOCAL_DIR: str = "backend/uploads"
    S3_ENDPOINT_URL: str = ""  # для S3-совместимых (Cloud.ru Object Storage)
    S3_REGION: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""

    # --- Спайн: контур интеграции со Стрим-КАД (шаг 5.2) ---
    # PROVISIONAL: пути/scopes К1/К2 вниз будут определены СОД (Ф3);
    # до этого значения временные (блокер-долг в TASKS.md §4).
    SPINE_ENABLED: bool = False
    SPINE_BASE_URL: str = ""
    SPINE_API_TOKEN: str = ""  # Bearer; только из .env, не логируется
    SPINE_SCOPES: str = ""  # CSV; пусто = локальная проверка scope отключена
    SPINE_TIMEOUT_SECONDS: float = 10.0
    SPINE_MAX_ATTEMPTS: int = 3
    SPINE_BACKOFF_BASE_SECONDS: float = 0.5
    SPINE_BACKOFF_FACTOR: float = 2.0
    SPINE_BACKOFF_MAX_SECONDS: float = 8.0
    SPINE_BACKOFF_JITTER: float = 0.2  # ±20% к задержке (анти-синхронизация)
    SPINE_OUTBOX_MAX_ATTEMPTS: int = 5
    SPINE_OUTBOX_BACKOFF_BASE_SECONDS: int = 60
    SPINE_OUTBOX_BACKOFF_MAX_SECONDS: int = 3600
    SPINE_PROJECT_STRUCTURES_PATH: str = ""  # GET 4A–4D; пусто = pull выкл.

    # --- Конструктор агентов СОД (К7, change gip-agent-builder-integration) ---
    # Fail-closed: выключенный флаг, пустой токен или пустой SOD_BASE_URL →
    # клиент не создаётся, BFF-маршруты отвечают 503 без сетевых вызовов.
    SOD_AGENT_BUILDER_ENABLED: bool = False
    # Корень API СОД, ВКЛЮЧАЯ /api/v1 (как SPINE_BASE_URL): например
    # https://sod.example.ru/api/v1. Клиент добавляет /agent-builder/...
    SOD_BASE_URL: str = ""
    # Bearer-токен ApiToken СОД со scope agent:*; только из секретов окружения.
    SOD_AGENT_BUILDER_TOKEN: str = ""
    # Ожидаемые scope токена (CSV); пусто = ни один вызов не разрешён.
    SOD_AGENT_BUILDER_SCOPES: str = "agent:read,agent:write,agent:run,agent:resume"
    SOD_AGENT_BUILDER_TIMEOUT_SECONDS: float = 10.0
    SOD_AGENT_BUILDER_MAX_ATTEMPTS: int = 3
    SOD_AGENT_BUILDER_BACKOFF_BASE_SECONDS: float = 0.5
    SOD_AGENT_BUILDER_BACKOFF_MAX_SECONDS: float = 8.0
    # Привязка компании СОД для диагностики; в запросы не передаётся
    # (компания определяется токеном СОД, К7 §1).
    SOD_AGENT_BUILDER_COMPANY: str = ""
    # Привязка проектов GIP → project_external_id СОД (реестр external_id):
    # CSV пар `gip_project_uuid=sod_project_external_id` через запятую.
    # Проект вне привязки → 409/404 без вызова СОД.
    SOD_AGENT_BUILDER_PROJECT_MAP: str = ""

    # --- CDE-tracker (change cde-tracker) ---
    # Функция учёта замечаний РД, плана выдачи, аналитики и экспорта.
    # Fail-closed: без включённого флага раздел не активен.
    CDE_ENABLED: bool = False
    # Источник синхронизации: vitrocad (legacy, Витрокад) | streamcad (СОД).
    CDE_SOURCE: str = "vitrocad"
    # Витрокад (legacy, read-only): ТЕ ЖЕ подключения, что были в vitro-tracker.
    VITRO_USER: str = ""
    VITRO_PASSWORD: str = ""
    VITRO_BASE_URL: str = "https://pdm-lakhta.ru"
    VITRO_VERIFY_SSL: bool = True
    # Префикс имён выгрузок (как в vitro-tracker).
    PROJECT_CODE: str = ""
    PROJECT_NAME: str = ""
    PROJECT_NAME_SHORT: str = ""
    # СОД «Стрим-кад»: данные по аналогии с Витрокадом (Q1).
    CDE_STREAMCAD_ENABLED: bool = False
    CDE_STREAMCAD_SCOPES: str = ""
    # Планировщик (APScheduler внутри backend).
    CDE_SYNC_ENABLED: bool = False
    CDE_SYNC_CRON: str = "0 2 * * *"
    CDE_SYNC_FULL_ON_START: bool = False
    # Проекты ГИП-Ассистента (UUID, CSV) для плановой синхронизации.
    CDE_SYNC_PROJECT_IDS: str = ""
    # Путь разового импорта существующей БД vitro-tracker.
    CDE_IMPORT_SQLITE_PATH: str = ""

    @property
    def cde_sync_project_ids(self) -> tuple[str, ...]:
        """Список UUID проектов для плановой синхронизации CDE-tracker."""
        return tuple(
            p.strip() for p in self.CDE_SYNC_PROJECT_IDS.split(",") if p.strip()
        )

    @property
    def vitrocad_ready(self) -> bool:
        """Витрокад-источник настроен (адрес и креды заданы)."""
        return bool(self.VITRO_BASE_URL.strip() and self.VITRO_USER.strip())

    @property
    def cde_streamcad_token(self) -> str:
        """Токен СОД для CDE-данных (общий с К7 клиентом)."""
        return self.SOD_AGENT_BUILDER_TOKEN.strip()

    @property
    def cde_streamcad_scopes_set(self) -> frozenset[str]:
        raw = self.CDE_STREAMCAD_SCOPES or self.SOD_AGENT_BUILDER_SCOPES
        return frozenset(s.strip() for s in raw.split(",") if s.strip())

    @property
    def cde_streamcad_ready(self) -> bool:
        """СОД-источник данных включён и настроен."""
        return bool(
            self.CDE_STREAMCAD_ENABLED
            and self.SOD_BASE_URL.strip()
            and self.cde_streamcad_token
        )

    @property
    def spine_scopes_set(self) -> set[str]:
        """Ожидаемые scope токена спайна (CSV → set)."""
        return {s.strip() for s in self.SPINE_SCOPES.split(",") if s.strip()}

    @property
    def agent_builder_scopes_set(self) -> frozenset[str]:
        """Ожидаемые scope сервисного токена К7 (CSV → frozenset)."""
        return frozenset(
            s.strip() for s in self.SOD_AGENT_BUILDER_SCOPES.split(",") if s.strip()
        )

    @property
    def agent_builder_project_map(self) -> dict[str, str]:
        """Привязка проектов GIP → project_external_id СОД (fail-closed)."""
        mapping: dict[str, str] = {}
        for pair in self.SOD_AGENT_BUILDER_PROJECT_MAP.split(","):
            key, sep, value = pair.partition("=")
            key = key.strip().lower()
            value = value.strip()
            if sep and key and value:
                mapping[key] = value
        return mapping

    @property
    def agent_builder_ready(self) -> bool:
        """Интеграция К7 включена и настроена (флаг + токен + адрес СОД)."""
        return bool(
            self.SOD_AGENT_BUILDER_ENABLED
            and self.SOD_AGENT_BUILDER_TOKEN.strip()
            and self.SOD_BASE_URL.strip()
        )

    @property
    def llm_external_allowed_hosts(self) -> frozenset[str]:
        """Разрешённые внешние хосты LLM (CSV → frozenset, fail-closed)."""
        return frozenset(
            h.strip().lower().rstrip(".")
            for h in self.LLM_EXTERNAL_ALLOWED_HOSTS.split(",")
            if h.strip()
        )

    @property
    def llm_local_allowed_hosts(self) -> frozenset[str]:
        """Хосты локального контура организации (CSV → frozenset)."""
        return frozenset(
            h.strip().lower().rstrip(".")
            for h in self.LLM_LOCAL_ALLOWED_HOSTS.split(",")
            if h.strip()
        )

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # ---------- Computed ----------

    @property
    def database_url(self) -> str:
        """Async URL для SQLAlchemy (asyncpg)."""
        return (
            f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    @property
    def sync_database_url(self) -> str:
        """Sync URL для Alembic / psycopg2."""
        return (
            f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def refresh_cookie_secure(self) -> bool:
        """Secure для refresh-cookie: явное значение или авто по окружению."""
        if self.AUTH_REFRESH_COOKIE_SECURE is not None:
            return self.AUTH_REFRESH_COOKIE_SECURE
        return self.APP_ENV == "prod"

    @property
    def refresh_cookie_samesite(self) -> str:
        """SameSite в нижнем регистре (значение проверяется на старте)."""
        return self.AUTH_REFRESH_COOKIE_SAMESITE.strip().lower() or "lax"

    @property
    def refresh_cookie_max_age(self) -> int:
        """Max-Age cookie = срок жизни refresh-токена."""
        return int(self.JWT_REFRESH_EXPIRE_DAYS * 24 * 60 * 60)

    @property
    def verification_code_secret(self) -> str:
        """Ключ HMAC для хеша кода подтверждения.

        Отдельная настройка нужна, чтобы ключ можно было ротировать без
        смены JWT_SECRET; пустое значение = JWT_SECRET (он и так обязателен
        в prod, см. `validate_jwt_secret`), чтобы не заводить второй секрет
        на каждом стенде.
        """
        return self.EMAIL_VERIFICATION_CODE_SECRET.strip() or self.JWT_SECRET


WEAK_JWT_SECRETS = {"", "change_me", "CHANGE_ME_RANDOM_64_CHARS"}

#: Признаки локального адреса: такая ссылка не откроется из письма на стенде.
_LOCAL_BASE_URL_MARKERS = ("localhost", "127.0.0.1", "0.0.0.0")


def validate_jwt_secret(app_env: str, secret: str) -> None:
    """Fail-fast: в prod секрет не должен быть плейсхолдером/коротким."""
    if app_env != "prod":
        return
    if secret in WEAK_JWT_SECRETS or len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET не настроен: задайте секрет длиной >= 32 символов "
            "для APP_ENV=prod"
        )


def validate_email_config(
    app_env: str, base_url: str, smtp_host: str
) -> None:
    """Проверить, что письмо вообще приведёт пользователя на рабочую страницу.

    С подтверждением по коду в письме больше нет ссылки с токеном, но есть
    указание «откройте сайт и введите код» — значит `APP_PUBLIC_BASE_URL`
    по-прежнему обязателен в prod (аудит M4). Дефолта
    `http://localhost:5173` нет: молча уехавший в письмо localhost — это
    адрес, который никто не откроет.

    - prod + настроенный SMTP + пустой/локальный `APP_PUBLIC_BASE_URL` →
      RuntimeError: почта работает, а адрес в письме заведомо нерабочий.
    - иначе (dev или SMTP выключен) → warning в лог, старт не блокируется:
      письма и так не уходят, а падать на стенде незачем.
    """
    base = base_url.strip()
    if base and not any(marker in base for marker in _LOCAL_BASE_URL_MARKERS):
        return
    if app_env == "prod" and smtp_host.strip():
        raise RuntimeError(
            "APP_PUBLIC_BASE_URL не настроен: для APP_ENV=prod укажите "
            "публичный адрес фронтенда (https://...), иначе из письма "
            "непонятно, куда вводить код подтверждения"
        )
    logger.warning(
        "APP_PUBLIC_BASE_URL=%r: адрес страницы ввода кода в письме будет "
        "нерабочим вне машины разработчика",
        base or "<пусто>",
    )


_KNOWN_SAMESITE = {"lax", "strict", "none"}

#: Двухуровневые публичные суффиксы, которые нужно знать, чтобы верно
#: определить «site» (см. `site_of`). Набор неполный осознанно: внешнюю
#: зависимость (publicsuffix2/tldextract) не добавляем.
_MULTI_PART_SUFFIXES = frozenset(
    {
        "co.uk",
        "org.uk",
        "com.ru",
        "msk.ru",
        "spb.ru",
        "org.ru",
        "net.ru",
        "com.au",
        "co.jp",
        "com.br",
        "com.tr",
        "co.kr",
        "com.cn",
    }
)


def site_of(url: str) -> tuple[str, str] | None:
    """«Site» в терминах cookie: `(схема, регистрируемый домен)`.

    Браузер считает запрос same-site по схеме + регистрируемому домену:
    порт и поддомены не важны (`app.example.ru` и `api.example.ru` — один
    site), а разные регистрируемые домены (`app.example.ru` и `api.other.ru`)
    — уже кросс-сайт, и cookie с `SameSite=Lax/Strict` не отправляется.

    Для IP-адресов, `localhost` и хостов из одной метки site — сам хост.
    Публичный суффикс определяется эвристикой: последние две метки, а для
    известных двухуровневых зон (`_MULTI_PART_SUFFIXES`) — три. Редкая
    многоуровневая зона может быть распознана неверно — осознанное упрощение.

    Возвращает `None`, если URL не задан или в нём нет хоста со схемой
    (`http://…`): проверять топологию тогда нечем.
    """
    raw = url.strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    host = (parts.hostname or "").rstrip(".").lower()
    scheme = (parts.scheme or "").lower()
    if not host or not scheme or "://" not in raw:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return (scheme, host)  # IP-адрес: site — сам адрес
    labels = host.split(".")
    if len(labels) == 1:  # localhost и подобные односоставные хосты
        return (scheme, host)
    suffix = ".".join(labels[-2:])
    if suffix in _MULTI_PART_SUFFIXES and len(labels) >= 3:
        suffix = ".".join(labels[-3:])
    return (scheme, suffix)


def _validate_cookie_topology(
    samesite: str,
    secure: bool,
    cors_origins: list[str],
    api_base_url: str,
) -> None:
    """Fail-fast (F-1): фронт и API на разных site при `SameSite != None`.

    `SameSite=Lax/Strict` означает «cookie уходит только на same-site
    запросы». Если фронт и API живут на разных сайтах (например,
    `app.example.ru` и `api.other.ru`), браузер сохранит cookie (её ставит
    сам API), но не приложит её к кросс-сайтовому XHR → каждый `refresh`
    вернёт 401, пользователь после каждой перезагрузки окажется «гостем»,
    и в логах не будет ни одной ошибки. Это и есть тихая неработоспособность,
    поэтому при известной топологии она превращается в отказ старта.

    Топология известна только когда оператор указал
    `AUTH_API_PUBLIC_BASE_URL`; пустое значение означает «API на том же
    origin, что и фронт» (относительный `/api` через прокси) — тогда
    проверять нечего.
    """
    api_site = site_of(api_base_url)
    if not api_base_url.strip():
        return
    if api_site is None:
        raise RuntimeError(
            f"AUTH_API_PUBLIC_BASE_URL={api_base_url!r}: нужен абсолютный URL "
            "со схемой (https://api.example.ru), иначе топология не "
            "проверяется и refresh-cookie может молча не работать"
        )
    # SameSite=None + Secure — единственный режим, в котором cookie
    # допустима на кросс-сайтовых запросах.
    if samesite == "none" and secure:
        return
    mismatched = [
        origin for origin in cors_origins if site_of(origin) not in (None, api_site)
    ]
    if not mismatched:
        return
    details = []
    for origin in mismatched:
        origin_site = site_of(origin)
        details.append(f"{origin} (site {origin_site})")
    raise RuntimeError(
        "Фронт и API на разных сайтах: CORS_ORIGINS "
        + ", ".join(details)
        + f" не совпадает по site с AUTH_API_PUBLIC_BASE_URL={api_base_url!r} "
        f"(site {api_site}), а AUTH_REFRESH_COOKIE_SAMESITE={samesite!r}. "
        "Браузер не отправит refresh-cookie с кросс-сайтового запроса, и "
        "refresh будет молча возвращать 401 после каждой перезагрузки. "
        "Решение: AUTH_REFRESH_COOKIE_SAMESITE=none + "
        "AUTH_REFRESH_COOKIE_SECURE=true (и HTTPS), либо один site для "
        "фронта и API"
    )


def validate_auth_cookie_config(
    cookie_name: str,
    samesite: str,
    secure: bool,
    cors_origins: list[str],
    api_base_url: str = "",
) -> None:
    """Fail-fast: refresh-cookie должна доехать до браузера и не течь.

    Проверяются условия, каждое из которых браузер трактует молча:
    - имя cookie непустое (иначе исключение на первом же ответе login);
    - `SameSite=None` без `Secure` браузер отбрасывает — cookie просто не
      появится, а вход будет «мигать» без единой ошибки в логах;
    - `CORS_ORIGINS=*` несовместим с `allow_credentials=True` (браузер
      отвергает ответ с `Access-Control-Allow-Origin: *` при учётных данных),
      поэтому origin'ы фронта перечисляются явно;
    - `SameSite=None` без явных абсолютных origin'ов — нет белого списка для
      проверки `Origin` на refresh/logout, т.е. CSRF-защиты не остаётся;
    - фронт и API на разных сайтах при `SameSite != None` — cookie не поедет
      с кросс-сайтового XHR и refresh молча перестанет работать (F-1).
    """
    if not cookie_name.strip():
        raise RuntimeError(
            "AUTH_REFRESH_COOKIE_NAME пуст: refresh-cookie не будет выставляться"
        )
    if samesite not in _KNOWN_SAMESITE:
        raise RuntimeError(
            f"AUTH_REFRESH_COOKIE_SAMESITE={samesite!r}: допустимо "
            f"{sorted(_KNOWN_SAMESITE)}"
        )
    if samesite == "none" and not secure:
        raise RuntimeError(
            "SameSite=None требует AUTH_REFRESH_COOKIE_SECURE=true: иначе "
            "браузер отбросит refresh-cookie"
        )
    if "*" in cors_origins:
        raise RuntimeError(
            "CORS_ORIGINS не может быть '*': refresh-cookie отправляется с "
            "credentials, браузер требует явный origin фронта"
        )
    if samesite == "none":
        # При SameSite=None браузер прикладывает cookie к кросс-origin
        # запросам, то есть сам cookie уже не защищает refresh/logout от
        # CSRF. Защита переносится на проверку Origin по белому списку
        # (`adapters/api/origin_guard.py`) — и белый список обязан быть.
        if not cors_origins:
            raise RuntimeError(
                "AUTH_REFRESH_COOKIE_SAMESITE=none требует непустой "
                "CORS_ORIGINS: без белого списка origin'ов проверять Origin "
                "на refresh/logout нечем"
            )
        malformed = [o for o in cors_origins if site_of(o) is None]
        if malformed:
            raise RuntimeError(
                "CORS_ORIGINS содержит не абсолютные origin'ы "
                f"({', '.join(malformed)}): при SameSite=None Origin "
                "сравнивается с ними дословно, нужен вид scheme://host[:port]"
            )
    _validate_cookie_topology(samesite, secure, cors_origins, api_base_url)


@lru_cache
def get_settings() -> Settings:
    """Singleton-настройки."""
    return Settings()


settings = get_settings()
