"""Журнал LLMCallLog: оценщик стоимости, маппинг модель↔домен, проводка usage.

Вынесено из `test_llm_call_log.py` (MINOR-4: каждый новый файл ≤800 строк).
Здесь же — проверка MAJOR-1 на реальных JSON-ответах OpenAI-совместимого и
Qwen адаптеров через RuntimeLLMAdapter с `LLM_PRICE_TABLE`: токены из `usage`
попадают в запись success, `cost_est`/`cost_status` считаются по таблице цен;
без usage или без цены — честно NULL/unknown.
"""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from backend.src.adapters.db.repositories.llm_call_log_repository import (
    SqlAlchemyLLMCallLogRepository,
)
from backend.src.adapters.llm.openai_compatible import OpenAICompatibleAdapter
from backend.src.adapters.llm.qwen import QwenAdapter
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.bootstrap import build_llm_cost_estimator
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_provider import LLMResult
from backend.src.domain.services.llm_cost import LLMCostEstimator
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallCostStatus,
    LLMCallStatus,
    LLMProvider,
)


class RecordingRecorder:
    """Фейковый приёмник журнала: копит записи в памяти."""

    def __init__(self) -> None:
        self.entries: list[LLMCallLog] = []

    async def __call__(self, entry: LLMCallLog) -> None:
        self.entries.append(entry)


class _AsyncValue:
    """Простой async-загрузчик с фиксированным значением."""

    def __init__(self, value) -> None:
        self.value = value

    async def __call__(self, *args, **kwargs):
        return self.value


def _settings(
    provider: LLMProvider,
    *,
    base_url: str | None,
    model_name: str,
) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name=model_name,
        base_url=base_url,
        id=uuid4(),
        updated_at=datetime.now(UTC),
    )


def _runtime(
    settings: LLMSettings,
    adapter,
    recorder: RecordingRecorder,
    estimator: LLMCostEstimator,
    *,
    external_hosts: frozenset[str] = frozenset(),
) -> RuntimeLLMAdapter:
    return RuntimeLLMAdapter(
        _AsyncValue(settings),
        _AsyncValue("sk-test-key"),
        _AsyncValue(
            Project(
                name="Test",
                code="TEST-001",
                data_security_level=DataSecurityLevel.GREEN,
            )
        ),
        adapter_factory=lambda _s, _k: adapter,
        external_allowed_hosts=external_hosts,
        call_log_recorder=recorder,
        cost_estimator=estimator,
    )


def _chat_response(content: str, usage: dict | None = None) -> httpx.Response:
    body: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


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


# ---------- MAJOR-1: реальный адаптер → Runtime → журнал ----------

_PRICE_TABLE = (
    '{"openai_compatible/gpt-test": {"input_per_1k": "0.10", '
    '"output_per_1k": "0.20"}}'
)


@pytest.mark.asyncio
async def test_real_openai_adapter_usage_through_runtime_records_known_cost():
    """Реальный JSON с usage → LLMResult → success с токенами и cost known."""
    recorder = RecordingRecorder()
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: _chat_response(
                "ok",
                {
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "total_tokens": 1500,
                },
            )
        )
    )
    adapter = OpenAICompatibleAdapter(
        model_name="gpt-test", base_url="https://llm.test/v1", client=client
    )
    estimator = build_llm_cost_estimator(
        SimpleNamespace(LLM_PRICE_TABLE=_PRICE_TABLE)
    )
    runtime = _runtime(
        _settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://llm.test/v1",
            model_name="gpt-test",
        ),
        adapter,
        recorder,
        estimator,
        external_hosts=frozenset({"llm.test"}),
    )
    try:
        result = await runtime.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert result == "ok"
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.SUCCESS
    assert entry.provider == "openai_compatible"
    assert entry.model == "gpt-test"
    assert (entry.input_tokens, entry.output_tokens, entry.total_tokens) == (
        1000,
        500,
        1500,
    )
    # (1000*0.10 + 500*0.20) / 1000 = 0.2
    assert entry.cost_est == Decimal("0.200000")
    assert isinstance(entry.cost_est, Decimal)
    assert entry.cost_status is LLMCallCostStatus.KNOWN


@pytest.mark.asyncio
async def test_real_openai_adapter_without_usage_keeps_tokens_and_cost_null():
    """usage нет → токены NULL, cost unknown даже при заполненной таблице цен."""
    recorder = RecordingRecorder()
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: _chat_response("ok"))
    )
    adapter = OpenAICompatibleAdapter(
        model_name="gpt-test", base_url="https://llm.test/v1", client=client
    )
    estimator = build_llm_cost_estimator(
        SimpleNamespace(LLM_PRICE_TABLE=_PRICE_TABLE)
    )
    runtime = _runtime(
        _settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://llm.test/v1",
            model_name="gpt-test",
        ),
        adapter,
        recorder,
        estimator,
        external_hosts=frozenset({"llm.test"}),
    )
    try:
        result = await runtime.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert result == "ok"
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.SUCCESS
    assert entry.input_tokens is None
    assert entry.output_tokens is None
    assert entry.total_tokens is None
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN


@pytest.mark.asyncio
async def test_real_qwen_adapter_usage_through_runtime_without_price_unknown():
    """Qwen (наследник) отдаёт usage; пустая LLM_PRICE_TABLE → cost unknown."""
    recorder = RecordingRecorder()
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: _chat_response(
                "qwen-ok",
                {
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    # total намеренно отсутствует — runtime выведет его сам
                },
            )
        )
    )
    adapter = QwenAdapter(client=client)
    estimator = build_llm_cost_estimator(
        SimpleNamespace(LLM_PRICE_TABLE="")
    )
    runtime = _runtime(
        _settings(
            LLMProvider.QWEN,
            base_url=None,
            model_name=QwenAdapter.DEFAULT_MODEL,
        ),
        adapter,
        recorder,
        estimator,
    )
    try:
        result = await runtime.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert result == "qwen-ok"
    entry = recorder.entries[0]
    assert entry.status is LLMCallStatus.SUCCESS
    assert entry.provider == "qwen"
    assert (entry.input_tokens, entry.output_tokens, entry.total_tokens) == (
        120,
        30,
        150,
    )
    assert entry.cost_est is None
    assert entry.cost_status is LLMCallCostStatus.UNKNOWN


@pytest.mark.asyncio
async def test_qwen_adapter_returns_llm_result_with_usage():
    """Прямой вызов QwenAdapter: usage из JSON → LLMResult (не голая строка)."""
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: _chat_response(
                "qwen-ok",
                {"prompt_tokens": 7, "completion_tokens": 3},
            )
        )
    )
    adapter = QwenAdapter(client=client)
    try:
        result = await adapter.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert isinstance(result, LLMResult)
    assert result.content == "qwen-ok"
    assert (result.input_tokens, result.output_tokens) == (7, 3)
    assert result.total_tokens is None  # вычисляет runtime, не адаптер
