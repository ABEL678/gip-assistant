"""Детерминированный MockProvider для dev/CI (T16).

Без сети: только stdlib `hashlib`; ответ зависит лишь от `(prompt,
system_prompt)` и не зависит от `project_id` и состояния экземпляра.
"""

import hashlib
from uuid import UUID

from backend.src.domain.ports.llm_provider import LLMProviderPort


class MockProvider(LLMProviderPort):
    """Детерминированный провайдер для dev/CI: без сети, только stdlib hashlib."""

    def __init__(self, *, model_name: str = "mock-model") -> None:
        self._model_name = model_name

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        *,
        project_id: UUID,
    ) -> str:
        payload = f"{system_prompt or ''}\n{prompt}"
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"mock:{digest}"

    async def health_check(self) -> bool:
        return True
