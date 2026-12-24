"""G-B12 · трассируемая контрактная матрица G-B02 (LLMCallLog, FR-9/FR-24).

Явная матрица исходов одного вызова ``RuntimeLLMAdapter.generate`` с
идентификаторами ``G-B02-01…G-B02-09``. Для каждого исхода проверяются:

* ровно одна запись журнала на попытку (включая отказ/ошибку/остановку);
* статус, policy/reason_code/error_code;
* usage/стоимость: ``known`` только по таблице цен и реальным токенам,
  «неизвестно» — это ``NULL``/``UNKNOWN``, никогда не 0;
* в записи нет сырых prompt/system_prompt/ ответа/ключа/текста ошибки и ПД —
  ни в одном поле dataclass-сущности ``LLMCallLog``.

Точечные тесты ``test_llm_call_log.py`` остаются как есть; эта матрица
добавляет сквозную таблицу «исход × суммаризация» и страж состава полей.
"""

import asyncio
import dataclasses
import json
from decimal import Decimal
from uuid import uuid4

import pytest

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
    LLMProviderPlacement,
)

RAW_PROMPT = "GB12-PROMPT: ПД — Иванов Иван Иванович, паспорт 45 08 123456"
RAW_SYSTEM = "GB12-SYSTEM: внутренняя инструкция"
RAW_ANSWER = "GB12-ANSWER: сырой ответ модели с ПД"
RAW_KEY = "sk-gb12-secret-key-000000"
FORBIDDEN_FIELDS = {
    "prompt",
    "system_prompt",
    "response",
    "content",
    "messages",
    "api_key",
    "raw_prompt",
    "raw_response",
}
PRICE = {
    "qwen/gb12-model": {"input_per_1k": "0.10", "output_per_1k": "0.30"}
}


class _Adapter(LLMProviderPort):
    def __init__(self, response=None, error: BaseException | None = None):
        self.response = response
        self.error = error

    async def generate(self, prompt, system_prompt=None, *, project_id):
        if self.error is not None:
            raise self.error
        return self.response

    async def health_check(self) -> bool:
        return True


class _Loader:
    def __init__(self, value):
        self.value = value

    async def __call__(self, *args, **kwargs):
        return self.value


class _Recorder:
    def __init__(self):
        self.entries: list[LLMCallLog] = []

    async def __call__(self, entry: LLMCallLog) -> None:
        self.entries.append(entry)


def _settings() -> LLMSettings:
    return LLMSettings(
        provider=LLMProvider.QWEN,
        model_name="gb12-model",
        base_url=None,
        is_active=True,
    )


# id -> (level, settings, adapter outcome, expected)
SCENARIOS = {
    "G-B02-01-success-text": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"response": RAW_ANSWER},
        {
            "status": LLMCallStatus.SUCCESS,
            "error_code": None,
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-02-success-usage-known": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"response": LLMResult(content=RAW_ANSWER, input_tokens=1000, output_tokens=500, total_tokens=1500)},
        {
            "status": LLMCallStatus.SUCCESS,
            "error_code": None,
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (1000, 500, 1500),
            "cost": Decimal("0.250000"),
            "cost_status": LLMCallCostStatus.KNOWN,
        },
    ),
    "G-B02-03-success-usage-no-price": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"response": LLMResult(content=RAW_ANSWER, input_tokens=1000, output_tokens=500)},
        {
            "status": LLMCallStatus.SUCCESS,
            "error_code": None,
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (1000, 500, 1500),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-04-error-provider": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"error": LLMProviderError(f"upstream 500 body: {RAW_ANSWER}", code="http_error")},
        {
            "status": LLMCallStatus.ERROR,
            "error_code": "http_error",
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-05-error-timeout": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"error": TimeoutError(f"timeout with {RAW_ANSWER}")},
        {
            "status": LLMCallStatus.ERROR,
            "error_code": "timeout",
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-06-error-invalid-response": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"response": object()},
        {
            "status": LLMCallStatus.ERROR,
            "error_code": "invalid_response",
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-07-stopped-cancelled": (
        DataSecurityLevel.GREEN,
        _settings(),
        {"error": asyncio.CancelledError()},
        {
            "status": LLMCallStatus.STOPPED,
            "error_code": "cancelled",
            "reason_code": "allowed_local",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
        },
    ),
    "G-B02-08-denied-red-external": (
        DataSecurityLevel.RED,
        LLMSettings(
            provider=LLMProvider.QWEN,
            model_name="gb12-model",
            base_url="https://qwen.allowed.ru/v1",
            placement=LLMProviderPlacement.EXTERNAL,
            is_active=True,
        ),
        {"response": RAW_ANSWER},
        {
            "status": LLMCallStatus.DENIED,
            "error_code": None,
            "reason_code": "red_external_forbidden",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
            "classification": "red",
        },
    ),
    "G-B02-09-denied-unknown-level": (
        None,
        _settings(),
        {"response": RAW_ANSWER},
        {
            "status": LLMCallStatus.DENIED,
            "error_code": None,
            "reason_code": "unknown_classification",
            "policy": "llm_data_security",
            "tokens": (None, None, None),
            "cost": None,
            "cost_status": LLMCallCostStatus.UNKNOWN,
            "classification": None,
        },
    ),
}
SCENARIO_ITEMS = [pytest.param(*value, id=key) for key, value in SCENARIOS.items()]


def _serialize(entry: LLMCallLog) -> str:
    return json.dumps(dataclasses.asdict(entry), ensure_ascii=False, default=str)


@pytest.mark.asyncio
@pytest.mark.parametrize("level,settings,outcome,expected", SCENARIO_ITEMS)
async def test_gb02_call_log_matrix(level, settings, outcome, expected):
    recorder = _Recorder()
    adapter = _Adapter(**outcome)
    use_price = expected["cost_status"] is LLMCallCostStatus.KNOWN
    runtime = RuntimeLLMAdapter(
        _Loader(settings),
        _Loader(RAW_KEY),
        _Loader(Project(name="G-B12", code="GB12", data_security_level=level)),
        ttl_seconds=60.0,
        clock=lambda: 0.0,
        adapter_factory=lambda _s, _k: adapter,
        call_log_recorder=recorder,
        cost_estimator=LLMCostEstimator.from_mapping(PRICE) if use_price else None,
    )
    correlation_id = f"gb12-{uuid4().hex}"
    project_id = uuid4()

    if expected["status"] is LLMCallStatus.SUCCESS:
        assert (
            await runtime.generate(
                RAW_PROMPT,
                RAW_SYSTEM,
                project_id=project_id,
                purpose="gb12_matrix",
                correlation_id=correlation_id,
                step="matrix",
            )
            == RAW_ANSWER
        )
    elif expected["status"] is LLMCallStatus.DENIED:
        with pytest.raises(LLMPolicyDeniedError) as exc_info:
            await runtime.generate(
                RAW_PROMPT,
                RAW_SYSTEM,
                project_id=project_id,
                purpose="gb12_matrix",
                correlation_id=correlation_id,
                step="matrix",
            )
        assert exc_info.value.code == expected["reason_code"]
    elif expected["status"] is LLMCallStatus.STOPPED:
        with pytest.raises(asyncio.CancelledError):
            await runtime.generate(
                RAW_PROMPT,
                RAW_SYSTEM,
                project_id=project_id,
                purpose="gb12_matrix",
                correlation_id=correlation_id,
                step="matrix",
            )
    else:
        with pytest.raises((LLMProviderError, TimeoutError)):
            await runtime.generate(
                RAW_PROMPT,
                RAW_SYSTEM,
                project_id=project_id,
                purpose="gb12_matrix",
                correlation_id=correlation_id,
                step="matrix",
            )

    # Ровно одна запись на попытку.
    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.correlation_id == correlation_id
    assert entry.purpose == "gb12_matrix"
    assert entry.project_id == project_id
    assert entry.step == "matrix"
    assert entry.provider == "qwen"
    assert entry.model == "gb12-model"
    assert entry.status is expected["status"]
    assert entry.policy == expected["policy"]
    assert entry.reason_code == expected["reason_code"]
    assert entry.error_code == expected["error_code"]
    if "classification" in expected:
        assert entry.classification == expected["classification"]
    assert (entry.input_tokens, entry.output_tokens, entry.total_tokens) == expected["tokens"]
    assert entry.cost_est == expected["cost"]
    assert entry.cost_status is expected["cost_status"]
    # Стоимость «неизвестно» никогда не превращается в 0.
    if expected["cost_status"] is LLMCallCostStatus.UNKNOWN:
        assert entry.cost_est is None

    # Страж состава сущности: колонок/полей под сырые тексты и ключи нет.
    field_names = {field.name for field in dataclasses.fields(entry)}
    assert field_names & FORBIDDEN_FIELDS == set()
    serialized = _serialize(entry)
    for secret_marker in (RAW_PROMPT, RAW_SYSTEM, RAW_ANSWER, RAW_KEY, "Иванов", "паспорт"):
        assert secret_marker not in serialized
    assert "sk-gb12" not in serialized
