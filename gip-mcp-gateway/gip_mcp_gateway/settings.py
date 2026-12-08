"""Настройки gateway (только из переменных окружения контейнера).

Корневой `.env` backend не читается: у сервиса свой env (`env_file: ../.env`
в compose передаёт переменные окружения, но файл настроек здесь не парсится).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    """Env-настройки MCP-шлюза."""

    model_config = SettingsConfigDict(
        env_prefix="",
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )

    # Куда ходить за данными (внутренняя сеть compose).
    BACKEND_BASE_URL: str = "http://backend:8000"
    # Сервисный JWT gateway→backend (scope rfi:read/rfi:write/agentlog:read/agentlog:write).
    GATEWAY_SERVICE_TOKEN: str = ""
    # Opaque-токен агента→gateway (Bearer на /mcp).
    GATEWAY_AGENT_TOKEN: str = ""
    # Профиль агента: единственный разрешённый в шаге 4.3 — agent_rfi.
    GATEWAY_AGENT_PROFILE: str = "agent_rfi"
    # Таймаут запроса к backend, секунды.
    REQUEST_TIMEOUT: float = 10.0


settings = GatewaySettings()
