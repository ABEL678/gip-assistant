"""Тесты журнала LLMCallLog (G-B02, FR-9/FR-24): unit без БД.

Проверяют: запись на каждый attempt (успех/ошибка/отказ/остановка), поля
контекста, usage/cost (known/unknown, не 0 как факт), latency, отсутствие
сырых prompt/response/ключей и текстов ошибок, отказ светофора без
расшифровки ключа. Персистентность в PostgreSQL — в
`test_llm_call_log_persist.py` (требует БД).
"""

import asyncio
import dataclasses
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import InvalidToken

from backend.src.adapters.db.repositories.llm_call_log_repository import (
    SqlAlchemyLLMCallLogRepository,
)
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_provider import (
    LLMProviderError,
    LLMProviderPort,
    LLMResult,
)
from backend.src.domain.services.llm_cost import LLMCostEstimator
from backend.src.domain.services.llm_data_security_policy import (
    LLMPolicyDeniedError,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallCostStatus,
    LLMCallStatus,
    LLMProvider,
)

RAW_PROMPT = "TOP-SECRET-PROMPT: персональные данные заказчика"
RAW_SYSTEM = "TOP-SECRET-SYSTEM"
RAW_ANSWER = "TOP-SECRET-ANSWER"
RAW_KEY = "sk-top-secret-key-000000"


class RecordingRecorder:
    """Фейковый приёмник журнала: копит записи в памяти."""

    def __init__(self) -> None:
        self.entries: list[LLMCallLog] = []

    async def __call__(self, entry: LLMCallLog) -> None:
        self.entries.append(entry)


class FakeAdapter(LLMProviderPort):
    """Фейковый провайдер: ответ/исключение/задержка по сценарию."""

    def __init__(self, response=None, error: BaseException | None = None) -> None:
        self.response = "ok" if response is None else response
        self.error = error
        self.calls: list[tuple[str, str | None, object]] = []

    async def generate(self, prompt, system_prompt=None, *, project_id):
        self.calls.append((prompt, system_prompt, project_id))
        if self.error is not None:
            raise self.error
        return self.response

    async def health_check(self) -> bool:
        return True


class FailingRecorder:
    """Журнал недоступен (например, БД упала)."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, entry: LLMCallLog) -> None:
        self.calls += 1
        raise RuntimeError("journal db down")


def _settings(
    provider: LLMProvider = LLMProvider.QWEN,
    *,
    base_url: str | None = None,
    model_name: str = "qwen-test",
) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name=model_name,
        base_url=base_url,
        id=uuid4(),
        updated_at=datetime.now(UTC),
    )


def _project(level: DataSecurityLevel | None = DataSecurityLevel.GREEN) -> Project:
    return Project(name="Test", code="TEST-001", data_security_level=level)


_UNSET = object()


def _runtime(
    *,
    settings: object = _UNSET,
    project: object = _UNSET,
    settings_loader=None,
    key_loader=None,
    adapter=None,
    factory=None,
    recorder=None,
    estimator=None,
    external_hosts: frozenset[str] = frozenset(),
):
    effective_settings = _settings() if settings is _UNSET else settings
    effective_project = _project() if project is _UNSET else project
    load_settings = settings_loader or _AsyncValue(effective_settings)
    load_key = key_loader or _AsyncValue(RAW_KEY)
    load_project = _AsyncValue(effective_project)
    runtime = RuntimeLLMAdapter(
        load_settings,
        load_key,
        load_project,
        ttl_seconds=60.0,
        clock=lambda: 0.0,
        adapter_factory=factory or (lambda _s, _k: adapter),
        external_allowed_hosts=external_hosts,
        call_log_recorder=recorder,
        cost_estimator=estimator,
    )
    return runtime, load_settings, load_key, load_project


class _AsyncValue:
    """Простой async-загрузчик с фиксированным значением/исключением."""

    def __init__(self, value=None, error: BaseException | None = None) -> None:
        self.value = value
        self.error = error
        self.awaited = 0

    async def __call__(self, *args, **kwargs):
        self.awaited += 1
        if self.error is not None:
            raise self.error
        return self.value


# ---------- успех ----------


@pytest.mark.asyncio
async def test_success_writes_entry_with_context_and_no_raw_texts():
    recorder = RecordingRecorder()
    adapter = FakeAdapter(response=RAW_ANSWER)
    project_id = uuid4()
    task_id = uuid4()
    runtime, _, _, _ = _runtime(
        adapter=adapter,
        recorder=recorder,
        project=_project(DataSecurityLevel.GREEN),
    )

    result = await runtime.generate(
        RAW_PROMPT,
        RAW_SYSTEM,
        project_id=project_id,
        purpose="rfi_prioritization",
        correlation_id="corr-123",
        task_id=task_id,
        prompt_version="prompt-v1",
        skill_version="skill-v2",
        step="rank_rfi",
    )

    assert result == RAW_ANSWER
    assert adapter.calls == [(RAW_PROMPT, RAW_SYSTEM, project_id)]
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.SUCCESS
    assert entry.correlation_id == "corr-123"
    assert entry.purpose == "rfi_prioritization"
    assert entry.project_id == project_id
    assert entry.task_id == task_id
    assert entry.provider == "qwen"
    assert entry.model == "qwen-test"
    assert entry.classification == "green"
    assert entry.prompt_version == "prompt-v1"
    assert entry.skill_version == "skill-v2"
    assert entry.step == "rank_rfi"
    # Строковый ответ адаптера usage не несёт — честно None/unknown.
    assert entry.input_tokens is None
    assert entry.output_tokens is None
    assert entry.total_tokens is None
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN
    assert entry.latency_ms >= 0
    assert entry.policy == "llm_data_security"
    assert entry.reason_code == "allowed_local"
    assert entry.error_code is None
    assert entry.created_at is None  # заполняет БД

    # Сырых текстов и ключей в записи журнала нет.
    names = {f.name for f in dataclasses.fields(LLMCallLog)}
    assert not ({"prompt", "system_prompt", "response", "content", "api_key"} & names)
    dumped = repr(entry)
    for raw in (RAW_PROMPT, RAW_SYSTEM, RAW_ANSWER, RAW_KEY, "TOP-SECRET"):
        assert raw not in dumped


@pytest.mark.asyncio
async def test_default_purpose_and_generated_correlation():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(adapter=FakeAdapter(), recorder=recorder)

    await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.purpose == "unspecified"
    assert entry.correlation_id
    assert UUID(entry.correlation_id)  # валидный UUID


@pytest.mark.asyncio
async def test_context_strings_clipped_and_blank_purpose_defaults():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(adapter=FakeAdapter(), recorder=recorder)

    await runtime.generate(
        "p",
        project_id=uuid4(),
        purpose="   ",
        correlation_id="c" * 500,
        prompt_version="v" * 500,
        skill_version="s" * 500,
        step="t" * 500,
    )

    entry = recorder.entries[0]
    assert entry.purpose == "unspecified"
    assert len(entry.correlation_id) == 64
    assert len(entry.prompt_version) == 100
    assert len(entry.skill_version) == 100
    assert len(entry.step) == 100


@pytest.mark.asyncio
async def test_success_with_llm_result_usage_and_cost_known():
    recorder = RecordingRecorder()
    estimator = LLMCostEstimator.from_mapping(
        {
            "qwen/qwen-test": {
                "input_per_1k": "0.10",
                "output_per_1k": "0.20",
            }
        }
    )
    adapter = FakeAdapter(
        response=LLMResult(content="ok", input_tokens=1000, output_tokens=500)
    )
    runtime, _, _, _ = _runtime(
        adapter=adapter, recorder=recorder, estimator=estimator
    )

    assert await runtime.generate("p", project_id=uuid4()) == "ok"

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.SUCCESS
    assert entry.input_tokens == 1000
    assert entry.output_tokens == 500
    assert entry.total_tokens == 1500  # выведено из input+output
    # (1000*0.10 + 500*0.20) / 1000 = 0.2
    assert entry.cost_est == Decimal("0.200000")
    assert entry.cost_status is LLMCallCostStatus.KNOWN


@pytest.mark.asyncio
async def test_llm_result_total_tokens_preserved_when_given():
    recorder = RecordingRecorder()
    adapter = FakeAdapter(
        response=LLMResult(
            content="ok", input_tokens=10, output_tokens=5, total_tokens=999
        )
    )
    runtime, _, _, _ = _runtime(adapter=adapter, recorder=recorder)

    await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert (entry.input_tokens, entry.output_tokens, entry.total_tokens) == (
        10,
        5,
        999,
    )


@pytest.mark.asyncio
async def test_tokens_but_no_price_or_unknown_model_keeps_cost_unknown():
    recorder = RecordingRecorder()
    estimator = LLMCostEstimator.from_mapping(
        {"qwen/other-model": {"input_per_1k": "1", "output_per_1k": "1"}}
    )
    adapter = FakeAdapter(
        response=LLMResult(content="ok", input_tokens=100, output_tokens=50)
    )
    runtime, _, _, _ = _runtime(
        adapter=adapter, recorder=recorder, estimator=estimator
    )

    await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.input_tokens == 100
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN


@pytest.mark.asyncio
async def test_price_configured_but_tokens_missing_keeps_cost_unknown():
    recorder = RecordingRecorder()
    estimator = LLMCostEstimator.from_mapping(
        {"qwen/qwen-test": {"input_per_1k": "1", "output_per_1k": "1"}}
    )
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(response="plain"), recorder=recorder, estimator=estimator
    )

    await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN


@pytest.mark.asyncio
async def test_llm_result_with_invalid_token_values_records_none():
    recorder = RecordingRecorder()
    adapter = FakeAdapter(
        response=LLMResult(
            content="ok",
            input_tokens=-5,  # type: ignore[arg-type]
            output_tokens=True,  # type: ignore[arg-type]
        )
    )
    runtime, _, _, _ = _runtime(adapter=adapter, recorder=recorder)

    await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.input_tokens is None
    assert entry.output_tokens is None
    assert entry.total_tokens is None


# ---------- ошибки провайдера / таймаут / отмена ----------


@pytest.mark.asyncio
async def test_provider_error_writes_error_entry_without_raw_message():
    recorder = RecordingRecorder()
    adapter = FakeAdapter(
        error=LLMProviderError(
            f"boom {RAW_PROMPT} {RAW_KEY}", code="network_error"
        )
    )
    runtime, _, _, _ = _runtime(adapter=adapter, recorder=recorder)

    with pytest.raises(LLMProviderError):
        await runtime.generate(
            RAW_PROMPT, project_id=uuid4(), purpose="summary"
        )

    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "network_error"
    assert entry.policy == "llm_data_security"
    assert entry.reason_code == "allowed_local"
    assert entry.purpose == "summary"
    assert entry.classification == "green"
    assert entry.latency_ms >= 0
    assert entry.input_tokens is None and entry.cost_est is None
    dumped = repr(entry)
    for raw in (RAW_PROMPT, RAW_KEY, "TOP-SECRET", "boom"):
        assert raw not in dumped


@pytest.mark.asyncio
async def test_provider_error_without_code_maps_to_provider_error():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(error=LLMProviderError("plain failure")),
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError):
        await runtime.generate("p", project_id=uuid4())

    assert recorder.entries[0].error_code == "provider_error"
    assert recorder.entries[0].status is LLMCallStatus.ERROR


@pytest.mark.asyncio
async def test_timeout_writes_error_entry_with_timeout_code():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(error=TimeoutError("slow")), recorder=recorder
    )

    with pytest.raises(TimeoutError):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "timeout"


@pytest.mark.asyncio
async def test_cancelled_writes_stopped_entry():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(error=asyncio.CancelledError()), recorder=recorder
    )

    with pytest.raises(asyncio.CancelledError):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.STOPPED
    assert entry.error_code == "cancelled"


@pytest.mark.asyncio
async def test_invalid_adapter_result_writes_error_entry():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(response=object()), recorder=recorder
    )

    with pytest.raises(LLMProviderError):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "invalid_response"


# ---------- отказы: политика и предусловия ----------


@pytest.mark.asyncio
async def test_policy_denied_writes_denied_entry_before_key_and_adapter():
    recorder = RecordingRecorder()
    key_loader = _AsyncValue(RAW_KEY)
    factory_calls: list[object] = []

    def factory(_settings, _key):
        factory_calls.append(_key)
        return FakeAdapter()

    runtime, _, _, _ = _runtime(
        settings=_settings(
            LLMProvider.QWEN, base_url="https://qwen.allowed.ru/v1"
        ),
        project=_project(DataSecurityLevel.RED),
        key_loader=key_loader,
        factory=factory,
        recorder=recorder,
        external_hosts=frozenset({"qwen.allowed.ru"}),
    )

    with pytest.raises(LLMPolicyDeniedError) as excinfo:
        await runtime.generate(
            RAW_PROMPT,
            project_id=uuid4(),
            purpose="rfi_prioritization",
            correlation_id="corr-denied",
        )

    assert excinfo.value.code == "red_external_forbidden"
    assert key_loader.awaited == 0
    assert factory_calls == []
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.DENIED
    assert entry.purpose == "rfi_prioritization"
    assert entry.correlation_id == "corr-denied"
    assert entry.classification == "red"
    assert entry.provider == "qwen"
    assert entry.model == "qwen-test"
    assert entry.policy == "llm_data_security"
    assert entry.reason_code == "red_external_forbidden"
    assert entry.error_code is None
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN
    assert entry.latency_ms >= 0
    assert RAW_PROMPT not in repr(entry)
    assert RAW_KEY not in repr(entry)


@pytest.mark.asyncio
async def test_yellow_external_denied_entry():
    recorder = RecordingRecorder()
    key_loader = _AsyncValue(RAW_KEY)
    runtime, _, _, _ = _runtime(
        settings=_settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://api.allowed.ru/v1"
        ),
        project=_project(DataSecurityLevel.YELLOW),
        key_loader=key_loader,
        factory=lambda _s, _k: FakeAdapter(),
        recorder=recorder,
        external_hosts=frozenset({"api.allowed.ru"}),
    )

    with pytest.raises(LLMPolicyDeniedError):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.DENIED
    assert entry.reason_code == "yellow_external_not_anonymized"
    assert entry.classification == "yellow"
    assert key_loader.awaited == 0


@pytest.mark.asyncio
async def test_unknown_level_denied_entry_classification_null():
    recorder = RecordingRecorder()
    key_loader = _AsyncValue(RAW_KEY)
    runtime, _, _, _ = _runtime(
        project=_project(None),
        key_loader=key_loader,
        factory=lambda _s, _k: FakeAdapter(),
        recorder=recorder,
    )

    with pytest.raises(LLMPolicyDeniedError) as excinfo:
        await runtime.generate("p", project_id=uuid4())

    assert excinfo.value.code == "unknown_classification"
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.DENIED
    assert entry.classification is None
    assert entry.reason_code == "unknown_classification"
    assert key_loader.awaited == 0


@pytest.mark.asyncio
async def test_missing_project_writes_denied_entry():
    recorder = RecordingRecorder()
    settings_loader = _AsyncValue(_settings())
    runtime, _, _, _ = _runtime(
        project=None,
        settings_loader=settings_loader,
        factory=lambda _s, _k: FakeAdapter(),
        recorder=recorder,
    )

    with pytest.raises(ValueError, match="не найден"):
        await runtime.generate("p", project_id=uuid4(), purpose="x")

    # До настроек/ключа дело не дошло.
    assert settings_loader.awaited == 0
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.DENIED
    assert entry.policy == "llm_request"
    assert entry.reason_code == "project_not_found"
    assert entry.provider is None and entry.model is None
    assert entry.classification is None


@pytest.mark.asyncio
async def test_no_active_settings_writes_denied_entry():
    recorder = RecordingRecorder()
    runtime, _, key_loader, _ = _runtime(
        settings=None,
        recorder=recorder,
        factory=lambda _s, _k: FakeAdapter(),
    )

    with pytest.raises(LLMProviderError, match="не настроена"):
        await runtime.generate("p", project_id=uuid4())

    assert key_loader.awaited == 0
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.DENIED
    assert entry.policy == "llm_runtime"
    assert entry.reason_code == "llm_not_configured"
    assert entry.provider is None


@pytest.mark.asyncio
async def test_key_decryption_error_writes_error_entry_and_skips_factory():
    recorder = RecordingRecorder()
    key_loader = _AsyncValue(error=InvalidToken())
    factory_calls: list[object] = []
    runtime, _, _, _ = _runtime(
        key_loader=key_loader,
        factory=lambda _s, _k: factory_calls.append(_k) or FakeAdapter(),
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError, match="ключ"):
        await runtime.generate("p", project_id=uuid4())

    assert key_loader.awaited == 1
    assert factory_calls == []
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "key_decryption_error"
    assert entry.policy == "llm_data_security"
    assert entry.reason_code == "allowed_local"


@pytest.mark.asyncio
async def test_adapter_factory_error_writes_error_entry():
    recorder = RecordingRecorder()

    def broken(_settings, _key):
        raise ValueError("bad params")

    runtime, _, _, _ = _runtime(factory=broken, recorder=recorder)

    with pytest.raises(LLMProviderError, match="адаптер"):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "adapter_init_error"


@pytest.mark.asyncio
async def test_settings_loader_error_writes_error_entry():
    recorder = RecordingRecorder()
    runtime, _, _, _ = _runtime(
        settings_loader=_AsyncValue(error=RuntimeError("db down")),
        recorder=recorder,
        factory=lambda _s, _k: FakeAdapter(),
    )

    with pytest.raises(LLMProviderError, match="настройки"):
        await runtime.generate("p", project_id=uuid4())

    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.ERROR
    assert entry.error_code == "settings_load_error"


# ---------- сбой записи журнала ----------


@pytest.mark.asyncio
async def test_journal_failure_on_success_is_fail_closed():
    recorder = FailingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(response=RAW_ANSWER), recorder=recorder
    )

    with pytest.raises(LLMProviderError) as excinfo:
        await runtime.generate("p", project_id=uuid4())

    assert excinfo.value.code == "call_log_write_error"
    assert recorder.calls == 1


@pytest.mark.asyncio
async def test_journal_failure_on_provider_error_preserves_original():
    recorder = FailingRecorder()
    runtime, _, _, _ = _runtime(
        adapter=FakeAdapter(error=LLMProviderError("x", code="http_error")),
        recorder=recorder,
    )

    with pytest.raises(LLMProviderError) as excinfo:
        await runtime.generate("p", project_id=uuid4())

    assert excinfo.value.code == "http_error"
    assert recorder.calls == 1


@pytest.mark.asyncio
async def test_journal_failure_on_policy_denial_preserves_denial():
    recorder = FailingRecorder()
    runtime, _, _, _ = _runtime(
        project=_project(DataSecurityLevel.RED),
        settings=_settings(
            LLMProvider.QWEN, base_url="https://qwen.allowed.ru/v1"
        ),
        external_hosts=frozenset({"qwen.allowed.ru"}),
        recorder=recorder,
        factory=lambda _s, _k: FakeAdapter(),
    )

    with pytest.raises(LLMPolicyDeniedError) as excinfo:
        await runtime.generate("p", project_id=uuid4())

    assert excinfo.value.code == "red_external_forbidden"
    assert recorder.calls == 1


@pytest.mark.asyncio
async def test_without_recorder_runtime_still_works():
    runtime, _, _, _ = _runtime(adapter=FakeAdapter(response="answer"))

    assert await runtime.generate("p", project_id=uuid4()) == "answer"


# ---------- оценщик стоимости ----------


def test_cost_estimator_empty_table_is_unknown():
    estimator = LLMCostEstimator.from_json("")
    cost, status = estimator.estimate(
        provider="qwen", model="m", input_tokens=10, output_tokens=5
    )
    assert cost is None
    assert status is LLMCallCostStatus.UNKNOWN


def test_cost_estimator_computes_decimal_cost():
    estimator = LLMCostEstimator.from_json(
        '{"qwen/m": {"input_per_1k": "0.10", "output_per_1k": "0.20"}}'
    )
    cost, status = estimator.estimate(
        provider="qwen", model="m", input_tokens=1000, output_tokens=500
    )
    assert status is LLMCallCostStatus.KNOWN
    assert cost == Decimal("0.200000")
    assert isinstance(cost, Decimal)


def test_cost_estimator_missing_tokens_or_model_is_unknown():
    estimator = LLMCostEstimator.from_json(
        '{"qwen/m": {"input_per_1k": "1", "output_per_1k": "1"}}'
    )
    assert estimator.estimate(
        provider="qwen", model="m", input_tokens=None, output_tokens=5
    ) == (None, LLMCallCostStatus.UNKNOWN)
    assert estimator.estimate(
        provider="qwen", model="other", input_tokens=1, output_tokens=1
    ) == (None, LLMCallCostStatus.UNKNOWN)
    assert estimator.estimate(
        provider=None, model=None, input_tokens=1, output_tokens=1
    ) == (None, LLMCallCostStatus.UNKNOWN)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"badkey": {"input_per_1k": "1", "output_per_1k": "1"}}',
        '{"qwen/m": "1"}',
        '{"qwen/m": {"input_per_1k": "-1", "output_per_1k": "1"}}',
        '{"qwen/m": {"input_per_1k": "abc", "output_per_1k": "1"}}',
        '{"qwen/m": {"input_per_1k": true, "output_per_1k": "1"}}',
        '{"qwen/m": {"output_per_1k": "1"}}',
    ],
)
def test_cost_estimator_invalid_table_raises(raw):
    with pytest.raises(ValueError):
        LLMCostEstimator.from_json(raw)


def test_cost_estimator_model_with_slash_kept():
    estimator = LLMCostEstimator.from_mapping(
        {
            "qwen/Qwen/Qwen2.5-7B-Instruct": {
                "input_per_1k": "0.5",
                "output_per_1k": "1",
            }
        }
    )
    cost, status = estimator.estimate(
        provider="qwen",
        model="Qwen/Qwen2.5-7B-Instruct",
        input_tokens=2000,
        output_tokens=0,
    )
    assert status is LLMCallCostStatus.KNOWN
    assert cost == Decimal("1.000000")


# ---------- маппинг модель↔домен (без БД) ----------


def test_llm_call_log_model_mapping_roundtrip():
    entry = LLMCallLog(
        correlation_id="corr-map",
        purpose="rfi_prioritization",
        project_id=uuid4(),
        task_id=uuid4(),
        provider="openai_compatible",
        model="gpt-x",
        classification="green",
        prompt_version="p1",
        skill_version="s1",
        step="step1",
        input_tokens=10,
        output_tokens=20,
        total_tokens=30,
        cost_est=Decimal("0.123456"),
        cost_status=LLMCallCostStatus.KNOWN,
        latency_ms=42,
        status=LLMCallStatus.SUCCESS,
        policy="llm_data_security",
        reason_code="allowed_external_allowlisted",
        error_code=None,
    )

    model = SqlAlchemyLLMCallLogRepository._to_model(entry)
    assert model.status == "success"
    assert model.cost_status == "known"
    assert model.cost_est == Decimal("0.123456")
    assert model.latency_ms == 42
    assert model.correlation_id == "corr-map"

    restored = SqlAlchemyLLMCallLogRepository._to_domain(model)
    assert restored.id == entry.id
    assert restored.status is LLMCallStatus.SUCCESS
    assert restored.cost_status is LLMCallCostStatus.KNOWN
    assert restored.cost_est == Decimal("0.123456")
    assert restored.classification == "green"
    assert restored.task_id == entry.task_id


def test_llm_call_log_model_mapping_denied_entry():
    entry = LLMCallLog(
        correlation_id="corr-denied",
        project_id=uuid4(),
        provider="qwen",
        model="m",
        classification="red",
        status=LLMCallStatus.DENIED,
        policy="llm_data_security",
        reason_code="red_external_forbidden",
        cost_status=LLMCallCostStatus.UNKNOWN,
    )
    model = SqlAlchemyLLMCallLogRepository._to_model(entry)
    assert model.status == "denied"
    assert model.cost_status == "unknown"
    assert model.cost_est is None
    assert model.purpose == "unspecified"
    restored = SqlAlchemyLLMCallLogRepository._to_domain(model)
    assert restored.status is LLMCallStatus.DENIED
    assert restored.cost_est is None
    assert restored.cost_status is LLMCallCostStatus.UNKNOWN
    assert restored.error_code is None
