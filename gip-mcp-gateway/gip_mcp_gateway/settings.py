"""Настройки gateway (только из переменных окружения контейнера).

Корневой `.env` backend не читается: у сервиса свой env (`env_file: ../.env`
в compose передаёт переменные окружения, но файл настроек здесь не парсится).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    """Env-настройки MCP-шлюза (G-B03/G-B04)."""

    model_config = SettingsConfigDict(
        env_prefix="",
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )

    # Куда ходить за данными (внутренняя сеть compose).
    BACKEND_BASE_URL: str = "http://backend:8000"
    # HS256-секрет, общий с backend (проверка agent-токенов на /mcp).
    GATEWAY_TOKEN_SECRET: str = ""
    # Обязательные issuer/audience agent-токена; совпадают с backend.
    GATEWAY_TOKEN_ISSUER: str = "gip-assistant"
    GATEWAY_AGENT_AUDIENCE: str = "gip-mcp-gateway"
    # Служебный JWT gateway→backend (jti/aud/iss/exp, реестр в БД).
    GATEWAY_SERVICE_TOKEN: str = ""
    # Профиль по умолчанию только для прямых/тестовых вызовов без HTTP-контекста.
    # В реальном /mcp профиль берётся из проверенного agent-токена.
    GATEWAY_AGENT_PROFILE: str = "agent_rfi"
    # Таймаут HTTP-запроса к backend, секунды.
    REQUEST_TIMEOUT: float = 10.0
    # Предельное время выполнения одного Tool (asyncio.wait_for), секунды.
    GATEWAY_TOOL_TIMEOUT_SECONDS: float = 15.0
    # Точечные переопределения таймаута по Tool: JSON {"create_rfi": 8}.
    GATEWAY_TOOL_TIMEOUT_OVERRIDES_JSON: str = ""
    # Скользящее окно квот, секунды.
    GATEWAY_QUOTA_WINDOW_SECONDS: int = 60
    # Разумные настраиваемые дефолты (не SLA): субъект / проект / Tool.
    GATEWAY_QUOTA_PER_SUBJECT: int = 120
    GATEWAY_QUOTA_PER_PROJECT: int = 300
    GATEWAY_QUOTA_PER_TOOL: int = 60
    # Точечные лимиты Tool: JSON {"create_rfi": 20}.
    GATEWAY_QUOTA_TOOL_OVERRIDES_JSON: str = ""


settings = GatewaySettings()
