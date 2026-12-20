"""Тесты RuntimeLLMAdapter: TTL, светофор, выбор провайдера (6.14b), журнал (T16)."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from cryptography.fernet import InvalidToken

from backend.src.adapters.llm.mock import MockProvider
from backend.src.adapters.llm.openai_compatible import OpenAICompatibleAdapter
from backend.src.adapters.llm.qwen import QwenAdapter
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_call_log import LLMCallLogRecorder
from backend.src.domain.ports.llm_provider import LLMProviderError, LLMProviderPort
from backend.src.domain.services.llm_routing import LLMCallReason, LLMRoutingRefusal
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


class FakeAdapter(LLMProviderPort):
    """Фейковый провайдер для тестов диспетчера."""

    def __init__(self, response: str = "ok", health: bool = True) -> None:
        self.response = response
        self.health = health
        self.closed = False
        self.calls: list[tuple[str, str | None, object]] = []

    async def generate(self, prompt, system_prompt=None, *, project_id) -> str:
        self.calls.append((prompt, system_prompt, project_id))
        return self.response

    async def health_check(self) -> bool:
        return self.health

    async def aclose(self) -> None:
        self.closed = True


class BlockingAdapter(FakeAdapter):
    """Адаптер, удерживающий generate до сигнала."""

    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def generate(self, prompt, system_prompt=None, *, project_id) -> str:
        self.started.set()
        await self.release.wait()
        return "ok"


class FakeRecorder(LLMCallLogRecorder):
    """Фейковый приёмник журнала; опционально падает после фиксации записи."""

    def __init__(self, error: Exception | None = None) -> None:
        self.entries: list[LLMCallLog] = []
        self.error = error

    async def record(self, entry: LLMCallLog) -> None:
        self.entries.append(entry)
        if self.error is not None:
            raise self.error


def _settings(
    provider: LLMProvider = LLMProvider.QWEN,
    *,
    base_url: str | None = None,
    model_name: str = "test-model",
    params: dict | None = None,
    settings_id=None,
) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name=model_name,
        base_url=base_url,
        params=params or {},
        id=settings_id or uuid4(),
        updated_at=datetime.now(UTC),
    )


def _project(level: DataSecurityLevel = DataSecurityLevel.GREEN) -> Project:
    return Project(name="Test", code="TEST-001", data_security_level=level)


def _runtime(
    *,
    settings: LLMSettings | None = None,
    project: Project | None = None,
    settings_loader=None,
    key_loader=None,
    factory=None,
    clock=None,
    recorder=None,
):
    load_settings = settings_loader or AsyncMock(return_value=settings)
    load_key = key_loader or AsyncMock(return_value="secret-key")
    load_project = AsyncMock(return_value=project)
    runtime = RuntimeLLMAdapter(
        load_settings,
        load_key,
        load_project,
        ttl_seconds=60.0,
        clock=clock or (lambda: 0.0),
        adapter_factory=factory,
        recorder=recorder,
    )
    return runtime, load_settings, load_key, load_project


@pytest.mark.asyncio
async def test_red_cloud_blocked_before_key_and_factory():
    runtime, _, key_loader, _ = _runtime(
        settings=_settings(LLMProvider.OPENAI_COMPATIBLE, base_url="https://x"),
        project=_project(DataSecurityLevel.RED),
        factory=AsyncMock(),
    )

    with pytest.raises(ValueError, match="красной зоне"):
        await runtime.generate("prompt", project_id=uuid4())

    key_loader.assert_not_awaited()


@pytest.mark.asyncio
async def test_red_qwen_allowed():
    fake = FakeAdapter()
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.QWEN),
        project=_project(DataSecurityLevel.RED),
        factory=lambda _s, _k: fake,
    )

    assert await runtime.generate("prompt", project_id=uuid4()) == "ok"


@pytest.mark.asyncio
async def test_green_cloud_allowed():
    fake = FakeAdapter()
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.OPENAI_COMPATIBLE, base_url="https://x"),
        project=_project(DataSecurityLevel.GREEN),
        factory=lambda _s, _k: fake,
    )

    assert await runtime.generate("prompt", project_id=uuid4()) == "ok"


@pytest.mark.asyncio
async def test_yellow_cloud_refused_before_key_and_factory():
    """ОВ-1: yellow × внешний LLM — отказ до ключа/фабрики, без фолбэка.

    Осознанная замена прежнего `test_yellow_cloud_allowed` (тот разрешал
    yellow × cloud): решение владельца ОВ-1 запрещает связку до отдельной
    спецификации обезличивания. Остальные тесты файла не менялись.
    """
    factory = AsyncMock()
    runtime, _, key_loader, _ = _runtime(
        settings=_settings(LLMProvider.OPENAI_COMPATIBLE, base_url="https://x"),
        project=_project(DataSecurityLevel.YELLOW),
        factory=factory,
    )

    with pytest.raises(LLMRoutingRefusal, match="жёлтой зоне") as exc_info:
        await runtime.generate("prompt", project_id=uuid4())

    assert exc_info.value.reason is LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN
    key_loader.assert_not_awaited()
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("level", "provider", "allowed", "reason"),
    [
        (DataSecurityLevel.GREEN, LLMProvider.QWEN, True, None),
        (DataSecurityLevel.GREEN, LLMProvider.OPENAI_COMPATIBLE, True, None),
        (DataSecurityLevel.YELLOW, LLMProvider.QWEN, True, None),
        (
            DataSecurityLevel.YELLOW,
            LLMProvider.OPENAI_COMPATIBLE,
            False,
            LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN,
        ),
        (DataSecurityLevel.RED, LLMProvider.QWEN, True, None),
        (
            DataSecurityLevel.RED,
            LLMProvider.OPENAI_COMPATIBLE,
            False,
            LLMCallReason.RED_EXTERNAL_FORBIDDEN,
        ),
    ],
)
async def test_runtime_traffic_light_matrix(level, provider, allowed, reason):
    """B2: рантайм 3×2 — разрешённые дают ответ, запрещённые — отказ политики."""
    fake = FakeAdapter("answer-ok")
    factory = MagicMock(return_value=fake)
    runtime, _, _, _ = _runtime(
        settings=_settings(provider, base_url="https://x"),
        project=_project(level),
        factory=factory,
    )

    if allowed:
        assert await runtime.generate("prompt", project_id=uuid4()) == "answer-ok"
        assert factory.call_count == 1
    else:
        with pytest.raises(LLMRoutingRefusal) as exc_info:
            await runtime.generate("prompt", project_id=uuid4())
        assert exc_info.value.reason is reason
        factory.assert_not_called()
        assert fake.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("level", "reason", "message_part"),
    [
        (
            DataSecurityLevel.YELLOW,
            LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN,
            "жёлтой зоне",
        ),
        (
            DataSecurityLevel.RED,
            LLMCallReason.RED_EXTERNAL_FORBIDDEN,
            "красной зоне",
        ),
    ],
)
async def test_external_refusal_no_fallback_and_no_wrapping(
    level, reason, message_part
):
    """B3/B4: отказ — до ключа и фабрики, без фолбэка, не обёрнут в LLMProviderError."""
    factory = AsyncMock()
    runtime, _, key_loader, _ = _runtime(
        settings=_settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://x",
            model_name="cloud-model",
        ),
        project=_project(level),
        factory=factory,
    )

    with pytest.raises(LLMRoutingRefusal, match=message_part) as exc_info:
        await runtime.generate("prompt", project_id=uuid4())

    assert exc_info.value.reason is reason
    assert not isinstance(exc_info.value, LLMProviderError)
    key_loader.assert_not_awaited()
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_refusal_does_not_bypass_or_close_warm_cache():
    """B5: green×cloud прогрел кэш → yellow×cloud отказ, адаптер не тронут."""
    fake = FakeAdapter()
    load_key = AsyncMock(return_value="secret-key")
    runtime, _, _, load_project = _runtime(
        settings=_settings(LLMProvider.OPENAI_COMPATIBLE, base_url="https://x"),
        project=_project(DataSecurityLevel.GREEN),
        key_loader=load_key,
        factory=lambda _s, _k: fake,
    )

    assert await runtime.generate("green", project_id=uuid4()) == "ok"
    assert len(fake.calls) == 1
    assert load_key.await_count == 1

    load_project.return_value = _project(DataSecurityLevel.YELLOW)
    with pytest.raises(LLMRoutingRefusal, match="жёлтой зоне"):
        await runtime.generate("yellow", project_id=uuid4())

    assert len(fake.calls) == 1
    assert load_key.await_count == 1
    assert fake.closed is False


@pytest.mark.asyncio
async def test_missing_project_stops_before_settings():
    settings_loader = AsyncMock()
    runtime, _, _, _ = _runtime(
        project=None,
        settings_loader=settings_loader,
        factory=AsyncMock(),
    )

    with pytest.raises(ValueError, match="не найден"):
        await runtime.generate("prompt", project_id=uuid4())

    settings_loader.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_active_settings_closes_cached_adapter():
    fake = FakeAdapter()
    settings = _settings()
    settings_loader = AsyncMock(return_value=settings)
    runtime, _, _, _ = _runtime(
        settings_loader=settings_loader,
        project=_project(),
        factory=lambda _s, _k: fake,
    )

    await runtime.generate("prompt", project_id=uuid4())
    settings_loader.return_value = None

    with pytest.raises(LLMProviderError, match="не настроена"):
        await runtime.generate("prompt", project_id=uuid4())

    assert fake.closed is True


@pytest.mark.asyncio
async def test_build_adapter_qwen_fields():
    runtime, _, _, _ = _runtime()
    settings = _settings(
        LLMProvider.QWEN,
        model_name="qwen-x",
        params={"temperature": 0.1},
    )

    adapter = runtime._build_adapter(settings, "key-1234")
    try:
        assert isinstance(adapter, QwenAdapter)
        assert adapter._model_name == "qwen-x"
        assert adapter._base_url == QwenAdapter.DEFAULT_BASE_URL
        assert adapter._api_key == "key-1234"
        assert adapter._params == {"temperature": 0.1}
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
async def test_build_adapter_openai_fields():
    runtime, _, _, _ = _runtime()
    settings = _settings(
        LLMProvider.OPENAI_COMPATIBLE,
        base_url="https://cloud.test/v1",
        model_name="gpt-x",
        params={"max_tokens": 10},
    )

    adapter = runtime._build_adapter(settings, "key-5678")
    try:
        assert isinstance(adapter, OpenAICompatibleAdapter)
        assert adapter._base_url == "https://cloud.test/v1"
        assert adapter._model_name == "gpt-x"
        assert adapter._api_key == "key-5678"
        assert adapter._params == {"max_tokens": 10}
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
async def test_build_openai_without_base_url_raises():
    runtime, _, _, _ = _runtime()
    settings = _settings(LLMProvider.OPENAI_COMPATIBLE, base_url=None)

    with pytest.raises(LLMProviderError, match="base_url"):
        runtime._build_adapter(settings, None)


@pytest.mark.asyncio
async def test_build_qwen_without_base_url_uses_default():
    runtime, _, _, _ = _runtime()
    settings = _settings(LLMProvider.QWEN, base_url=None)

    adapter = runtime._build_adapter(settings, None)
    try:
        assert adapter._base_url == QwenAdapter.DEFAULT_BASE_URL
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
async def test_api_key_passed_to_factory():
    captured: dict[str, str | None] = {}

    def factory(_settings, api_key):
        captured["key"] = api_key
        return FakeAdapter()

    runtime, _, key_loader, _ = _runtime(
        settings=_settings(),
        project=_project(),
        key_loader=AsyncMock(return_value="secret-key"),
        factory=factory,
    )

    await runtime.generate("prompt", project_id=uuid4())

    assert captured["key"] == "secret-key"
    key_loader.assert_awaited_once()


@pytest.mark.asyncio
async def test_prompt_and_return_passthrough():
    fake = FakeAdapter("answer")
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: fake,
    )
    project_id = uuid4()

    result = await runtime.generate(
        "PROMPT",
        "SYSTEM",
        project_id=project_id,
    )

    assert result == "answer"
    assert fake.calls == [("PROMPT", "SYSTEM", project_id)]


@pytest.mark.asyncio
async def test_ttl_reuses_adapter():
    clock = [0.0]
    adapters: list[FakeAdapter] = []

    def factory(_settings, _key):
        adapter = FakeAdapter()
        adapters.append(adapter)
        return adapter

    runtime, _, key_loader, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=factory,
        clock=lambda: clock[0],
    )

    await runtime.generate("one", project_id=uuid4())
    await runtime.generate("two", project_id=uuid4())

    assert len(adapters) == 1
    key_loader.assert_awaited_once()


@pytest.mark.asyncio
async def test_ttl_expiry_rebuilds_and_closes_old():
    clock = [0.0]
    adapters: list[FakeAdapter] = []

    def factory(_settings, _key):
        adapter = FakeAdapter()
        adapters.append(adapter)
        return adapter

    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=factory,
        clock=lambda: clock[0],
    )

    await runtime.generate("one", project_id=uuid4())
    clock[0] = 61.0
    await runtime.generate("two", project_id=uuid4())

    assert len(adapters) == 2
    assert adapters[0].closed is True


@pytest.mark.asyncio
async def test_invalidate_resets_cache():
    adapters: list[FakeAdapter] = []

    def factory(_settings, _key):
        adapter = FakeAdapter()
        adapters.append(adapter)
        return adapter

    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=factory,
    )

    await runtime.generate("one", project_id=uuid4())
    await runtime.invalidate()
    assert adapters[0].closed is True

    await runtime.generate("two", project_id=uuid4())
    assert len(adapters) == 2


@pytest.mark.asyncio
async def test_deactivate_and_settings_change_do_not_reuse_adapter():
    adapters: list[FakeAdapter] = []

    def factory(_settings, _key):
        adapter = FakeAdapter()
        adapters.append(adapter)
        return adapter

    first = _settings()
    second = _settings(settings_id=uuid4())
    settings_loader = AsyncMock(return_value=first)
    runtime, _, _, _ = _runtime(
        settings_loader=settings_loader,
        project=_project(),
        factory=factory,
    )

    await runtime.generate("one", project_id=uuid4())
    settings_loader.return_value = None
    with pytest.raises(LLMProviderError):
        await runtime.generate("two", project_id=uuid4())
    assert adapters[0].closed is True

    settings_loader.return_value = second
    await runtime.generate("three", project_id=uuid4())
    assert len(adapters) == 2


@pytest.mark.asyncio
async def test_health_check_without_settings_returns_false():
    runtime, _, _, _ = _runtime(
        settings_loader=AsyncMock(return_value=None),
        project=_project(),
    )

    assert await runtime.health_check() is False


@pytest.mark.asyncio
async def test_health_check_delegates():
    fake = FakeAdapter(health=True)
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: fake,
    )

    assert await runtime.health_check() is True

    fake.health = False
    # Повторный вызов использует тот же адаптер из TTL-кэша.
    assert await runtime.health_check() is False


@pytest.mark.asyncio
async def test_health_check_build_error_returns_false():
    def factory(_settings, _key):
        raise LLMProviderError("boom")

    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=factory,
    )

    assert await runtime.health_check() is False


@pytest.mark.asyncio
async def test_invalidate_does_not_close_in_flight_adapter():
    adapter = BlockingAdapter()
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: adapter,
    )

    task = asyncio.create_task(runtime.generate("prompt", project_id=uuid4()))
    await adapter.started.wait()

    await runtime.invalidate()
    assert adapter.closed is False

    adapter.release.set()
    assert await task == "ok"
    await asyncio.sleep(0)
    assert adapter.closed is True


@pytest.mark.asyncio
async def test_loader_errors_are_wrapped():
    runtime, _, _, _ = _runtime(
        settings_loader=AsyncMock(side_effect=RuntimeError("db")),
        project=_project(),
    )
    with pytest.raises(LLMProviderError, match="настройки"):
        await runtime.generate("prompt", project_id=uuid4())

    fake = FakeAdapter()
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        key_loader=AsyncMock(side_effect=InvalidToken()),
        factory=lambda _s, _k: fake,
    )
    with pytest.raises(LLMProviderError, match="ключ"):
        await runtime.generate("prompt", project_id=uuid4())

    def broken_factory(_settings, _key):
        raise ValueError("bad")

    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=broken_factory,
    )
    with pytest.raises(LLMProviderError, match="адаптер"):
        await runtime.generate("prompt", project_id=uuid4())


@pytest.mark.asyncio
async def test_unknown_provider_raises():
    runtime, _, _, _ = _runtime()
    settings = _settings(provider=cast(LLMProvider, "unknown"))

    with pytest.raises(LLMProviderError, match="Неизвестный"):
        runtime._build_adapter(settings, None)


# ---------- B8: MOCK в рантайме (T16) ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("level", list(DataSecurityLevel))
async def test_mock_provider_runtime_allowed_on_every_level(level):
    """B8: MOCK в рантайме — на green/yellow/red ok, детерминированный ответ, без сети."""
    settings = _settings(LLMProvider.MOCK, model_name="mock-1")
    runtime, _, _, _ = _runtime(
        settings=settings,
        project=_project(level),
    )

    assert isinstance(runtime._build_adapter(settings, None), MockProvider)
    assert await runtime.generate("ping", project_id=uuid4()) == "mock:4616533c3b295d8a"
    assert await runtime.health_check() is True


# ---------- C1–C11: запись журнала в рантайме (T16) ----------


@pytest.mark.asyncio
async def test_c1_success_records_ok_after_adapter_answer():
    """C1: успех — одна запись ok, reason=None, снимок полей; запись после ответа."""
    order: list[str] = []

    class OrderedAdapter(FakeAdapter):
        async def generate(self, prompt, system_prompt=None, *, project_id) -> str:
            order.append("generate")
            return await super().generate(prompt, system_prompt, project_id=project_id)

    class OrderedRecorder(FakeRecorder):
        async def record(self, entry: LLMCallLog) -> None:
            order.append("record")
            await super().record(entry)

    recorder = OrderedRecorder()
    project = _project(DataSecurityLevel.GREEN)
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.QWEN, model_name="qwen-model"),
        project=project,
        factory=lambda _s, _k: OrderedAdapter("answer"),
        recorder=recorder,
    )

    result = await runtime.generate("prompt", project_id=uuid4())

    assert result == "answer"
    assert order == ["generate", "record"]
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.outcome is LLMCallOutcome.OK
    assert entry.reason is None
    assert entry.provider is LLMProvider.QWEN
    assert entry.model_name == "qwen-model"
    assert entry.sensitivity is DataSecurityLevel.GREEN
    assert entry.project_id == project.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("level", "reason"),
    [
        (DataSecurityLevel.YELLOW, LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN),
        (DataSecurityLevel.RED, LLMCallReason.RED_EXTERNAL_FORBIDDEN),
    ],
)
async def test_c2_refusal_records_refused(level, reason):
    """C2: отказ yellow/red × cloud — одна запись refused с причиной уровня."""
    recorder = FakeRecorder()
    project = _project(level)
    runtime, _, _, _ = _runtime(
        settings=_settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://x",
            model_name="cloud-model",
        ),
        project=project,
        factory=AsyncMock(),
        recorder=recorder,
    )

    with pytest.raises(LLMRoutingRefusal):
        await runtime.generate("prompt", project_id=uuid4())

    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.outcome is LLMCallOutcome.REFUSED
    assert entry.reason == reason.value
    assert entry.provider is LLMProvider.OPENAI_COMPATIBLE
    assert entry.model_name == "cloud-model"
    assert entry.sensitivity is level
    assert entry.project_id == project.id


@pytest.mark.asyncio
async def test_c3_no_active_settings_records_error():
    """C3: нет активной настройки — error/settings_unavailable, provider/model None."""
    recorder = FakeRecorder()
    project = _project(DataSecurityLevel.YELLOW)
    runtime, _, _, _ = _runtime(
        settings_loader=AsyncMock(return_value=None),
        project=project,
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError, match="не настроена"):
        await runtime.generate("prompt", project_id=uuid4())

    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.outcome is LLMCallOutcome.ERROR
    assert entry.reason == LLMCallReason.SETTINGS_UNAVAILABLE.value
    assert entry.provider is None
    assert entry.model_name is None
    assert entry.sensitivity is DataSecurityLevel.YELLOW
    assert entry.project_id == project.id


@pytest.mark.asyncio
async def test_c4_settings_loader_error_records_settings_unavailable():
    """C4: ошибка загрузчика настроек — запись error/settings_unavailable + проброс."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        settings_loader=AsyncMock(side_effect=LLMProviderError("db down")),
        project=_project(),
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError, match="db down"):
        await runtime.generate("prompt", project_id=uuid4())

    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.outcome is LLMCallOutcome.ERROR
    assert entry.reason == LLMCallReason.SETTINGS_UNAVAILABLE.value
    assert entry.provider is None
    assert entry.model_name is None


@pytest.mark.asyncio
async def test_c5_key_or_factory_error_records_adapter_unavailable():
    """C5: ошибка ключа или фабрики — error/adapter_unavailable + проброс LLMProviderError."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.QWEN, model_name="qwen-model"),
        project=_project(),
        key_loader=AsyncMock(side_effect=InvalidToken()),
        factory=lambda _s, _k: FakeAdapter(),
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError, match="ключ"):
        await runtime.generate("prompt", project_id=uuid4())

    assert len(recorder.entries) == 1
    assert recorder.entries[0].outcome is LLMCallOutcome.ERROR
    assert recorder.entries[0].reason == LLMCallReason.ADAPTER_UNAVAILABLE.value
    assert recorder.entries[0].provider is LLMProvider.QWEN

    recorder2 = FakeRecorder()

    def broken_factory(_settings, _key):
        raise LLMProviderError("boom factory")

    runtime2, _, _, _ = _runtime(
        settings=_settings(LLMProvider.QWEN, model_name="qwen-model"),
        project=_project(),
        factory=broken_factory,
        recorder=recorder2,
    )

    with pytest.raises(LLMProviderError, match="boom factory"):
        await runtime2.generate("prompt", project_id=uuid4())

    assert len(recorder2.entries) == 1
    assert recorder2.entries[0].outcome is LLMCallOutcome.ERROR
    assert recorder2.entries[0].reason == LLMCallReason.ADAPTER_UNAVAILABLE.value
    assert recorder2.entries[0].model_name == "qwen-model"


class RaisingAdapter(FakeAdapter):
    def __init__(self, exc: Exception) -> None:
        super().__init__()
        self._exc = exc

    async def generate(self, prompt, system_prompt=None, *, project_id) -> str:
        raise self._exc


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        LLMProviderError("provider boom"),
        TimeoutError("timeout"),
        ValueError("bad format"),
    ],
)
async def test_c6_adapter_generate_error_records_provider_error(exc):
    """C6: исключение adapter.generate — error/provider_error + тот же тип исключения."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.QWEN, model_name="qwen-model"),
        project=_project(),
        factory=lambda _s, _k: RaisingAdapter(exc),
        recorder=recorder,
    )

    with pytest.raises(type(exc)) as exc_info:
        await runtime.generate("prompt", project_id=uuid4())

    assert exc_info.value is exc
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.outcome is LLMCallOutcome.ERROR
    assert entry.reason == LLMCallReason.PROVIDER_ERROR.value
    assert entry.provider is LLMProvider.QWEN
    assert entry.model_name == "qwen-model"


@pytest.mark.asyncio
async def test_c7_project_not_found_or_load_error_records_nothing():
    """C7: проект не найден / ошибка загрузки проекта — журнал не пишется."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        project=None,
        settings_loader=AsyncMock(),
        recorder=recorder,
    )
    with pytest.raises(ValueError, match="не найден"):
        await runtime.generate("prompt", project_id=uuid4())
    assert recorder.entries == []

    recorder2 = FakeRecorder()
    runtime2, _, _, load_project = _runtime(
        project=_project(),
        settings_loader=AsyncMock(),
        recorder=recorder2,
    )
    load_project.side_effect = LLMProviderError("project load failed")
    with pytest.raises(LLMProviderError, match="project load failed"):
        await runtime2.generate("prompt", project_id=uuid4())
    assert recorder2.entries == []


@pytest.mark.asyncio
async def test_c8_health_check_never_records():
    """C8: health_check (успех/неудача/без настроек) журнал не пишет."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: FakeAdapter(health=True),
        recorder=recorder,
    )
    assert await runtime.health_check() is True

    fake = FakeAdapter(health=False)
    runtime2, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: fake,
        recorder=recorder,
    )
    assert await runtime2.health_check() is False

    runtime3, _, _, _ = _runtime(
        settings_loader=AsyncMock(return_value=None),
        project=_project(),
        recorder=recorder,
    )
    assert await runtime3.health_check() is False
    assert recorder.entries == []


@pytest.mark.asyncio
async def test_c9_recorder_failure_on_success_returns_answer_and_warns(caplog):
    """C9: сбой recorder на успехе — ответ возвращается, warning без prompt/response."""
    recorder = FakeRecorder(error=RuntimeError("journal down"))
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: FakeAdapter("SECRET_ANSWER"),
        recorder=recorder,
    )

    with caplog.at_level(logging.WARNING, logger="backend.src.adapters.llm.runtime"):
        result = await runtime.generate(
            "SECRET_PROMPT", "SECRET_SYSTEM", project_id=uuid4()
        )

    assert result == "SECRET_ANSWER"
    assert any("llm_call_log_write_failed" in m for m in caplog.messages)
    logged = " ".join(caplog.messages)
    assert "SECRET_PROMPT" not in logged
    assert "SECRET_SYSTEM" not in logged
    assert "SECRET_ANSWER" not in logged


@pytest.mark.asyncio
async def test_c10_recorder_failure_does_not_mask_refusal_or_error():
    """C10: сбой recorder на отказе/ошибке — исходное исключение сохраняется."""
    recorder = FakeRecorder(error=RuntimeError("journal down"))
    runtime, _, _, _ = _runtime(
        settings=_settings(LLMProvider.OPENAI_COMPATIBLE, base_url="https://x"),
        project=_project(DataSecurityLevel.RED),
        factory=AsyncMock(),
        recorder=recorder,
    )
    with pytest.raises(LLMRoutingRefusal, match="красной зоне"):
        await runtime.generate("prompt", project_id=uuid4())

    recorder2 = FakeRecorder(error=RuntimeError("journal down"))
    runtime2, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: RaisingAdapter(LLMProviderError("provider boom")),
        recorder=recorder2,
    )
    with pytest.raises(LLMProviderError, match="provider boom"):
        await runtime2.generate("prompt", project_id=uuid4())
    assert len(recorder2.entries) == 1


@pytest.mark.asyncio
async def test_c11_entry_contains_no_prompt_or_response_texts():
    """C11: в записи журнала нет текстов промпта/системного промпта/ответа."""
    recorder = FakeRecorder()
    runtime, _, _, _ = _runtime(
        settings=_settings(),
        project=_project(),
        factory=lambda _s, _k: FakeAdapter("SECRET_ANSWER"),
        recorder=recorder,
    )

    answer = await runtime.generate(
        "SECRET_PROMPT", "SECRET_SYSTEM", project_id=uuid4()
    )

    assert answer == "SECRET_ANSWER"
    rendered = repr(recorder.entries[0])
    for sentinel in ("SECRET_PROMPT", "SECRET_SYSTEM", "SECRET_ANSWER", "secret-key"):
        assert sentinel not in rendered
