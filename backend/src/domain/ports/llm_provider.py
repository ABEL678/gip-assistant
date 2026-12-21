"""Порт LLM-провайдера (6.14a/6.14b)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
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


@dataclass(frozen=True)
class LLMResult:
    """Ответ провайдера с необязательным usage (G-B02, FR-9).

    Адаптеры, которые уже получают токены от провайдера, могут вернуть
    `LLMResult` вместо строки — runtime запишет токены в `llm_call_logs`.
    Если провайдер usage не вернул — поля остаются `None` (не выдумываются).
    """

    content: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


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
    ) -> str | LLMResult:
        """Сгенерировать ответ.

        `project_id` обязателен: по нему проверяется светофор
        `Project.data_security_level`. Возврат — строка либо `LLMResult`
        (G-B02: с usage, если адаптер его получает).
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
