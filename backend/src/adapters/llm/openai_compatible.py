"""OpenAI-compatible HTTP-адаптер LLM (6.14b)."""

import logging
import time
from typing import Any

import httpx

from backend.src.domain.ports.llm_provider import (
    LLMProviderError,
    LLMProviderPort,
    LLMResult,
)

logger = logging.getLogger(__name__)


class OpenAICompatibleAdapter(LLMProviderPort):
    """Адаптер провайдера с OpenAI-совместимым API."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        *,
        model_name: str,
        base_url: str,
        api_key: str | None = None,
        params: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 60.0,
        connect_timeout: float = 5.0,
        health_timeout: float = 5.0,
    ) -> None:
        if not model_name.strip():
            raise ValueError("model_name не может быть пустым")

        normalized_url = base_url.strip().rstrip("/")
        if not normalized_url.startswith(("http://", "https://")):
            raise ValueError("base_url должен начинаться с http:// или https://")

        self._model_name = model_name.strip()
        self._base_url = normalized_url
        self._api_key = api_key or None
        self._params = {
            key: value
            for key, value in (params or {}).items()
            if value is not None
        }
        self._health_timeout = health_timeout
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=connect_timeout)
        )

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        *,
        project_id,
    ) -> LLMResult:
        """Сгенерировать ответ через /chat/completions.

        Возвращает `LLMResult`: `content` — текст ответа, токены — из блока
        `usage` ответа провайдера (G-B02). Отсутствующее/частичное/невалидное
        поле `usage` → соответствующий токен `None` (не выдумываем).
        """
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self._model_name,
            "messages": messages,
            "temperature": self._params.get("temperature", 0.2),
            "max_tokens": self._params.get("max_tokens", 1024),
        }

        started = time.monotonic()
        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=self._headers(),
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "llm_error provider=%s status=network error=%s",
                self.provider_name,
                type(exc).__name__,
            )
            raise LLMProviderError(
                f"LLM-провайдер недоступен: {type(exc).__name__}",
                code="network_error",
            ) from exc

        if not 200 <= response.status_code < 300:
            logger.warning(
                "llm_error provider=%s status=%s",
                self.provider_name,
                response.status_code,
            )
            raise LLMProviderError(
                f"LLM-провайдер вернул HTTP {response.status_code}",
                code="http_error",
            )

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning(
                "llm_error provider=%s status=invalid_response",
                self.provider_name,
            )
            raise LLMProviderError(
                "LLM-провайдер вернул некорректный ответ",
                code="invalid_response",
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError(
                "LLM-провайдер вернул пустой ответ",
                code="empty_response",
            )

        logger.info(
            "llm_response provider=%s duration_ms=%d",
            self.provider_name,
            int((time.monotonic() - started) * 1000),
        )
        input_tokens, output_tokens, total_tokens = _parse_usage(data)
        return LLMResult(
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    async def health_check(self) -> bool:
        """Проверить доступность провайдера. Никогда не бросает."""
        try:
            response = await self._client.get(
                f"{self._base_url}/models",
                headers=self._headers(),
                timeout=self._health_timeout,
            )
        except Exception:
            return False

        if 200 <= response.status_code < 300:
            return True
        if response.status_code in (404, 405):
            return await self._health_fallback()
        return False

    async def aclose(self) -> None:
        """Закрыть собственный HTTP-клиент."""
        if self._owns_client:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _health_fallback(self) -> bool:
        """Минимальный chat-completion для шлюзов без /models."""
        payload = {
            "model": self._model_name,
            "messages": [{"role": "user", "content": "ping"}],
            "temperature": 0,
            "max_tokens": 1,
        }
        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=self._headers(),
                timeout=self._health_timeout,
            )
        except Exception:
            return False
        return 200 <= response.status_code < 300


def _parse_usage(data: Any) -> tuple[int | None, int | None, int | None]:
    """Достать токены из `usage` OpenAI-совместимого ответа.

    Нет блока/поле нечисловое/отрицательное/`bool` → `None`; исключений не
    поднимает, чтобы не ломать разбор валидного ответа модели.
    """
    if not isinstance(data, dict):
        return None, None, None
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    return (
        _token_count(usage.get("prompt_tokens")),
        _token_count(usage.get("completion_tokens")),
        _token_count(usage.get("total_tokens")),
    )


def _token_count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value
