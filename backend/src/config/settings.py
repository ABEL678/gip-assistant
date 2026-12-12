"""Настройки приложения. Загружаются из .env в корне репо."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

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

    # --- Auth / Gateway (шаг 4.3) ---
    # HS256-секрет сервисного токена gateway→backend.
    # Пусто = сервисная поверхность /api/agent-gateway выключена (все вызовы → 401).
    GATEWAY_TOKEN_SECRET: str = ""

    # --- Telegram ---
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_DIGEST_CRON: str = "0 9 * * *"
    TELEGRAM_PROXY: str = ""
    # Шаг 6.1: команды к БД (/link, /status) и digest отключены до сервисного механизма.
    TELEGRAM_BOT_DB_COMMANDS: bool = False

    # --- Email (задача 6.1a «Email-подтверждение») ---
    # Срок жизни ссылки подтверждения. Одноразовость обеспечивает БД.
    EMAIL_VERIFICATION_TOKEN_TTL_HOURS: int = Field(default=24, gt=0)
    # База ссылки в письме (прод — gip-assistant.ru).
    APP_PUBLIC_BASE_URL: str = "http://localhost:5173"
    # SMTP-транспорт писем. Пустой SMTP_HOST = транспорт выключен: письмо не
    # уходит, регистрация от этого не падает (в лог — warning без токена).
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""  # только из .env, не логируется
    SMTP_FROM: str = "noreply@gip-assistant.ru"
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT_SECONDS: float = 10.0

    # --- LLM ---
    LLM_ENCRYPTION_KEY: str = ""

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

    @property
    def spine_scopes_set(self) -> set[str]:
        """Ожидаемые scope токена спайна (CSV → set)."""
        return {s.strip() for s in self.SPINE_SCOPES.split(",") if s.strip()}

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


WEAK_JWT_SECRETS = {"", "change_me", "CHANGE_ME_RANDOM_64_CHARS"}


def validate_jwt_secret(app_env: str, secret: str) -> None:
    """Fail-fast: в prod секрет не должен быть плейсхолдером/коротким."""
    if app_env != "prod":
        return
    if secret in WEAK_JWT_SECRETS or len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET не настроен: задайте секрет длиной >= 32 символов "
            "для APP_ENV=prod"
        )


@lru_cache
def get_settings() -> Settings:
    """Singleton-настройки."""
    return Settings()


settings = get_settings()
