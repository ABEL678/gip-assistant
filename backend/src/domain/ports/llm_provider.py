"""Порт LLM-провайдера (6.14a/6.14b)."""

from abc import ABC, abstractmethod
from uuid import UUID


class LLMProviderError(RuntimeError):
    """Ошибка LLM-провайдера (сеть, HTTP, формат ответа, настройки).

    `code` — машинный код ошибки без секретов и сырых сообщений (G-B02:
    попадает в журнал `llm_call_logs.error_code`). Может быть не задан.
    """

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


#: Базовый URL локальной Qwen по умолчанию (петлевой контур, vLLM/Ollama).
#: Используется и адаптером, и светофором данных (G-B01), чтобы «локальность»
#: по умолчанию не расходилась с фактическим endpoint.
DEFAULT_LOCAL_QWEN_BASE_URL = "http://localhost:8000/v1"


class LLMProviderPort(ABC):
    """Контракт LLM-провайдера.

    Реализации (`QwenAdapter`, `OpenAICompatibleAdapter`,
    `RuntimeLLMAdapter`) — 6.14b.
    """

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        *,
        project_id: UUID,
    ) -> str:
        """Сгенерировать ответ.

        `project_id` обязателен: по нему проверяется светофор
        `Project.data_security_level`.
        """

    @abstractmethod
    async def health_check(self) -> bool:
        """Проверить доступность провайдера."""

    async def aclose(self) -> None:
        """Освободить ресурсы (HTTP-клиент). По умолчанию — no-op."""
        return None

    async def invalidate(self) -> None:
        """Сбросить кэш настроек/клиентов (диспетчер). По умолчанию — no-op."""
        return None
