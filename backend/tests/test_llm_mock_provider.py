"""Тесты MockProvider (T16, R1, группа A): контракт порта, детерминизм, без сети."""

import inspect
import socket
from uuid import uuid4

import httpx
import pytest

from backend.src.adapters.llm import mock as mock_module
from backend.src.adapters.llm.mock import MockProvider
from backend.src.domain.ports.llm_provider import LLMProviderPort


@pytest.mark.asyncio
async def test_mock_deterministic_exact_answer():
    """A1: проверочные литералы sha256; повтор даёт тот же ответ."""
    provider = MockProvider()

    first = await provider.generate("ping", project_id=uuid4())
    second = await provider.generate("ping", project_id=uuid4())
    with_system = await provider.generate("ping", "SYS", project_id=uuid4())

    assert first == "mock:4616533c3b295d8a"
    assert second == first
    assert with_system == "mock:364ef14cc6bbcf13"


@pytest.mark.asyncio
async def test_mock_different_prompt_different_answer():
    """A2: prompt и system_prompt влияют на ответ; project_id — нет."""
    provider = MockProvider()
    project_a = uuid4()
    project_b = uuid4()

    ping = await provider.generate("ping", project_id=project_a)
    ping2 = await provider.generate("ping2", project_id=project_a)
    ping_other_project = await provider.generate("ping", project_id=project_b)
    ping_system = await provider.generate("ping", "SYS", project_id=project_a)

    assert ping != ping2
    assert ping == ping_other_project
    assert ping != ping_system


@pytest.mark.asyncio
async def test_mock_is_stateless_across_calls():
    """A3: 100 вызовов одного входа → один ответ (состояние не накапливается)."""
    provider = MockProvider()
    project_id = uuid4()

    answers = {await provider.generate("same", project_id=project_id) for _ in range(100)}

    assert len(answers) == 1


@pytest.mark.asyncio
async def test_mock_no_network(monkeypatch):
    """A4: сеть не используется — сокеты/httpx взрываются, вызовы проходят."""
    provider = MockProvider()

    def _boom(*_args, **_kwargs):
        raise RuntimeError("network is disabled in MockProvider")

    monkeypatch.setattr(socket, "socket", _boom)
    monkeypatch.setattr(httpx, "AsyncClient", _boom)

    assert (await provider.generate("ping", project_id=uuid4())).startswith("mock:")
    assert await provider.health_check() is True

    source = inspect.getsource(mock_module)
    for forbidden in ("httpx", "socket", "urllib", "requests", "os.environ"):
        assert forbidden not in source


@pytest.mark.asyncio
async def test_mock_health_check_true():
    """A5: health_check → True; aclose() — наследуемый no-op."""
    provider = MockProvider()

    assert await provider.health_check() is True
    await provider.aclose()


@pytest.mark.asyncio
async def test_mock_satisfies_port():
    """A6: MockProvider — реализация LLMProviderPort; project_id обязателен."""
    provider = MockProvider()

    assert isinstance(provider, LLMProviderPort)
    assert (await provider.generate("prompt", project_id=uuid4())).startswith("mock:")
