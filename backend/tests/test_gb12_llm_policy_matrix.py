"""G-B12 · трассируемая контрактная матрица G-B01 (светофор данных LLM, FR-13/152-ФЗ).

Явная матрица «уровень × провайдер × URL-класс × placement × allowlist» с
идентификаторами кейсов ``G-B01-01…G-B01-39``. Каждый кейс проверяется дважды:

1. чистая доменная политика ``evaluate_llm_call_policy`` → allow/deny и код;
2. ``RuntimeLLMAdapter.generate`` → для deny ключ не расшифровывается и фабрика
   адаптера не вызывается; для allow — вызываются; в журнал попадает ровно
   одна запись со статусом и кодом, соответствующим решению.

Существующие точечные тесты (``test_llm_policy.py``,
``test_runtime_llm_adapter.py``) не дублируются, а дополняются полной
перекрёстной матрицей и её runtime-контрактом.
"""

import json
from dataclasses import asdict
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest

from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_provider import LLMProviderPort
from backend.src.domain.services.llm_data_security_policy import (
    LLMPolicyDeniedError,
    evaluate_llm_call_policy,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallStatus,
    LLMProvider,
    LLMProviderPlacement,
)

RAW_PROMPT = "GB12-PROMPT: Секретные ПД заказчика — Иванов Иван Иванович"
RAW_SYSTEM = "GB12-SYSTEM: служебная инструкция"
RAW_ANSWER = "GB12-ANSWER: ответ модели"
RAW_KEY = "sk-gb12-secret-key-000000"

LOCAL_LOOPBACK = "http://localhost:8000/v1"
LOCAL_LOOPBACK_IP = "http://127.0.0.1:8000/v1"
LOCAL_LOOPBACK_IPV6 = "http://[::1]:8000/v1"
LOCAL_ORG = "http://llm.corp.local:8000/v1"
EXTERNAL_HTTPS = "https://api.allowed.ru/v1"
EXTERNAL_HTTPS_QWEN = "https://qwen.allowed.ru/v1"
EXTERNAL_HTTP = "http://api.allowed.ru/v1"

EXT_ALLOW = frozenset({"api.allowed.ru", "qwen.allowed.ru"})
LOCAL_ALLOW = frozenset({"llm.corp.local"})
NO_HOSTS: frozenset[str] = frozenset()
LOCAL = LLMProviderPlacement.LOCAL
EXTERNAL = LLMProviderPlacement.EXTERNAL
QWEN = LLMProvider.QWEN
OPENAI = LLMProvider.OPENAI_COMPATIBLE


def _case(level, provider, url, placement, ext, local, allowed, code):
    return (level, provider, url, placement, ext, local, allowed, code)


# (level, provider, base_url, placement, external_allowed, local_allowed, allowed, code)
POLICY_CASES = [
    _case(DataSecurityLevel.RED, QWEN, LOCAL_LOOPBACK, None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.RED, QWEN, LOCAL_LOOPBACK, LOCAL, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.RED, QWEN, LOCAL_LOOPBACK, EXTERNAL, NO_HOSTS, NO_HOSTS, False, "placement_mismatch"),
    _case(DataSecurityLevel.RED, QWEN, LOCAL_ORG, None, NO_HOSTS, LOCAL_ALLOW, True, "allowed_local"),
    _case(DataSecurityLevel.RED, QWEN, LOCAL_ORG, None, NO_HOSTS, NO_HOSTS, False, "red_external_forbidden"),
    _case(DataSecurityLevel.RED, QWEN, EXTERNAL_HTTPS_QWEN, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "red_external_forbidden"),
    _case(DataSecurityLevel.RED, QWEN, EXTERNAL_HTTPS_QWEN, LOCAL, EXT_ALLOW, NO_HOSTS, False, "placement_mismatch"),
    _case(DataSecurityLevel.RED, OPENAI, "http://localhost:11434/v1", None, NO_HOSTS, NO_HOSTS, False, "red_provider_forbidden"),
    _case(DataSecurityLevel.RED, OPENAI, "http://localhost:11434/v1", LOCAL, NO_HOSTS, NO_HOSTS, False, "red_provider_forbidden"),
    _case(DataSecurityLevel.RED, OPENAI, EXTERNAL_HTTPS, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "red_external_forbidden"),
    _case(DataSecurityLevel.YELLOW, QWEN, LOCAL_LOOPBACK, None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.YELLOW, QWEN, LOCAL_ORG, None, NO_HOSTS, LOCAL_ALLOW, True, "allowed_local"),
    _case(DataSecurityLevel.YELLOW, QWEN, EXTERNAL_HTTPS_QWEN, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "yellow_external_not_anonymized"),
    _case(DataSecurityLevel.YELLOW, QWEN, EXTERNAL_HTTPS_QWEN, LOCAL, EXT_ALLOW, NO_HOSTS, False, "placement_mismatch"),
    _case(DataSecurityLevel.YELLOW, OPENAI, "http://localhost:11434/v1", None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.YELLOW, OPENAI, EXTERNAL_HTTPS, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "yellow_external_not_anonymized"),
    _case(DataSecurityLevel.YELLOW, OPENAI, EXTERNAL_HTTP, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "yellow_external_not_anonymized"),
    _case(DataSecurityLevel.GREEN, QWEN, LOCAL_LOOPBACK, None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.GREEN, QWEN, EXTERNAL_HTTPS_QWEN, EXTERNAL, EXT_ALLOW, NO_HOSTS, True, "allowed_external_allowlisted"),
    _case(DataSecurityLevel.GREEN, QWEN, EXTERNAL_HTTPS_QWEN, None, NO_HOSTS, NO_HOSTS, False, "endpoint_not_allowlisted"),
    _case(DataSecurityLevel.GREEN, QWEN, "http://qwen.allowed.ru/v1", EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "external_requires_https"),
    _case(DataSecurityLevel.GREEN, OPENAI, "http://localhost:11434/v1", None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.GREEN, OPENAI, EXTERNAL_HTTPS, EXTERNAL, EXT_ALLOW, NO_HOSTS, True, "allowed_external_allowlisted"),
    _case(DataSecurityLevel.GREEN, OPENAI, EXTERNAL_HTTPS, None, EXT_ALLOW, NO_HOSTS, True, "allowed_external_allowlisted"),
    _case(DataSecurityLevel.GREEN, OPENAI, "https://evil.example.com/v1", EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "endpoint_not_allowlisted"),
    _case(DataSecurityLevel.GREEN, OPENAI, EXTERNAL_HTTP, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "external_requires_https"),
    _case(DataSecurityLevel.GREEN, OPENAI, None, None, NO_HOSTS, NO_HOSTS, False, "invalid_endpoint"),
    _case(DataSecurityLevel.GREEN, QWEN, "https://user:pass@localhost/v1", None, NO_HOSTS, NO_HOSTS, False, "invalid_endpoint"),
    _case(DataSecurityLevel.GREEN, QWEN, "ftp://localhost/v1", None, NO_HOSTS, NO_HOSTS, False, "invalid_endpoint"),
    _case(None, QWEN, LOCAL_LOOPBACK, None, NO_HOSTS, NO_HOSTS, False, "unknown_classification"),
    _case(cast(DataSecurityLevel, "unknown"), OPENAI, EXTERNAL_HTTPS, EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "unknown_classification"),
    _case(DataSecurityLevel.GREEN, QWEN, LOCAL_LOOPBACK, cast(LLMProviderPlacement, "cloud"), NO_HOSTS, NO_HOSTS, False, "unknown_placement"),
    _case(DataSecurityLevel.GREEN, cast(LLMProvider, "unknown_provider"), LOCAL_LOOPBACK, None, NO_HOSTS, NO_HOSTS, False, "unknown_provider"),
    _case(DataSecurityLevel.GREEN, QWEN, LOCAL_LOOPBACK_IP, None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.GREEN, QWEN, LOCAL_LOOPBACK_IPV6, None, NO_HOSTS, NO_HOSTS, True, "allowed_local"),
    _case(DataSecurityLevel.GREEN, QWEN, "https://API.Allowed.RU/v1", EXTERNAL, EXT_ALLOW, NO_HOSTS, True, "allowed_external_allowlisted"),
    _case(DataSecurityLevel.GREEN, OPENAI, "https://api.allowed.ru.evil.example/v1", EXTERNAL, EXT_ALLOW, NO_HOSTS, False, "endpoint_not_allowlisted"),
    _case(DataSecurityLevel.GREEN, QWEN, "https://llm.corp.local/v1", None, NO_HOSTS, NO_HOSTS, False, "endpoint_not_allowlisted"),
    _case(DataSecurityLevel.GREEN, OPENAI, EXTERNAL_HTTPS, LOCAL, EXT_ALLOW, NO_HOSTS, False, "placement_mismatch"),
]
POLICY_CASES = [
    pytest.param(*row, id=f"G-B01-{i:02d}")
    for i, row in enumerate(POLICY_CASES, start=1)
]


def _settings(provider, base_url, placement) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name="gb12-model",
        base_url=base_url,
        placement=placement,
        is_active=True,
    )


class _Loader:
    def __init__(self, value):
        self.value = value
        self.awaited = 0

    async def __call__(self, *args, **kwargs):
        self.awaited += 1
        return self.value


class _Adapter(LLMProviderPort):
    async def generate(self, prompt, system_prompt=None, *, project_id):
        return RAW_ANSWER

    async def health_check(self) -> bool:
        return True


class _Recorder:
    def __init__(self):
        self.entries: list[LLMCallLog] = []

    async def __call__(self, entry: LLMCallLog) -> None:
        self.entries.append(entry)


@pytest.mark.parametrize(
    "level,provider,url,placement,ext,local,expected_allowed,expected_code",
    POLICY_CASES,
)
def test_gb01_policy_matrix(level, provider, url, placement, ext, local, expected_allowed, expected_code):
    decision = evaluate_llm_call_policy(
        level,
        _settings(provider, url, placement),
        external_allowed_hosts=ext,
        local_allowed_hosts=local,
    )
    assert decision.allowed is expected_allowed
    assert decision.code == expected_code


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "level,provider,url,placement,ext,local,expected_allowed,expected_code",
    POLICY_CASES,
)
async def test_gb01_runtime_matrix_is_decided_before_key_and_factory(
    level, provider, url, placement, ext, local, expected_allowed, expected_code
):
    project = Project(name="G-B12", code="GB12", data_security_level=level)
    recorder = _Recorder()
    key_loader = _Loader(RAW_KEY)
    factory_calls = []

    def factory(_settings_arg, _key_arg):
        factory_calls.append((_settings_arg, _key_arg))
        return _Adapter()

    runtime = RuntimeLLMAdapter(
        _Loader(_settings(provider, url, placement)),
        key_loader,
        _Loader(project),
        ttl_seconds=60.0,
        clock=lambda: 0.0,
        adapter_factory=factory,
        external_allowed_hosts=ext,
        local_allowed_hosts=local,
        call_log_recorder=recorder,
    )

    if expected_allowed:
        result = await runtime.generate(
            RAW_PROMPT, RAW_SYSTEM, project_id=uuid4(), purpose="gb12_matrix"
        )
        assert result == RAW_ANSWER
        assert key_loader.awaited == 1
        assert len(factory_calls) == 1
    else:
        with pytest.raises(LLMPolicyDeniedError) as exc_info:
            await runtime.generate(
                RAW_PROMPT, RAW_SYSTEM, project_id=uuid4(), purpose="gb12_matrix"
            )
        assert exc_info.value.code == expected_code
        # Отказ светофора — строго до расшифровки ключа и фабрики адаптера.
        assert key_loader.awaited == 0
        assert factory_calls == []

    assert len(recorder.entries) == 1
    entry = recorder.entries[0]
    assert entry.purpose == "gb12_matrix"
    assert entry.provider in {"qwen", "openai_compatible", "unknown_provider"}
    assert entry.reason_code == expected_code
    expected_status = LLMCallStatus.SUCCESS if expected_allowed else LLMCallStatus.DENIED
    assert entry.status is expected_status
    if not expected_allowed:
        assert entry.cost_est is None
        assert entry.input_tokens is None
    serialized = json.dumps(asdict(entry), ensure_ascii=False, default=str)
    assert RAW_PROMPT not in serialized
    assert RAW_SYSTEM not in serialized
    assert RAW_KEY not in serialized
    assert entry.cost_est is None or isinstance(entry.cost_est, Decimal)
    assert isinstance(entry.project_id, UUID)
