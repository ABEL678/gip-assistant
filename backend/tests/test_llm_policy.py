"""Контрактные тесты светофора данных LLM (G-B01, FR-13/152-ФЗ).

Чистые unit-тесты доменной политики `evaluate_llm_call_policy`: без сети,
БД и расшифровки ключей. Проверяют матрицу «уровень × провайдер × endpoint ×
placement × allowlist». Runtime-контракт (отказ до ключа/адаптера) — в
`test_runtime_llm_adapter.py`.
"""

from typing import cast

import pytest

from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.services.llm_data_security_policy import (
    LLMPolicyDeniedError,
    evaluate_llm_call_policy,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMProvider,
    LLMProviderPlacement,
)


def _settings(
    provider: LLMProvider = LLMProvider.QWEN,
    *,
    base_url: str | None = None,
    placement: LLMProviderPlacement | str | None = None,
    model_name: str = "test-model",
) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name=model_name,
        base_url=base_url,
        placement=cast(LLMProviderPlacement | None, placement),
    )


def _eval(
    level,
    settings: LLMSettings,
    *,
    external: set[str] | None = None,
    local: set[str] | None = None,
):
    return evaluate_llm_call_policy(
        level,
        settings,
        external_allowed_hosts=frozenset(external or ()),
        local_allowed_hosts=frozenset(local or ()),
    )


# ---------- red ----------


def test_red_external_qwen_denied_even_if_allowlisted():
    decision = _eval(
        DataSecurityLevel.RED,
        _settings(LLMProvider.QWEN, base_url="https://qwen.example.ru/v1"),
        external={"qwen.example.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "red_external_forbidden"
    assert decision.placement is LLMProviderPlacement.EXTERNAL
    assert "красной зоне" in decision.reason


def test_red_default_local_qwen_allowed():
    decision = _eval(DataSecurityLevel.RED, _settings(LLMProvider.QWEN))
    assert decision.allowed is True
    assert decision.code == "allowed_local"
    assert decision.placement is LLMProviderPlacement.LOCAL


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/v1",
        "http://127.0.0.1:8000/v1",
        "http://[::1]:8000/v1",
        "http://localhost:11434/v1",
    ],
)
def test_red_loopback_qwen_allowed(url):
    decision = _eval(
        DataSecurityLevel.RED,
        _settings(LLMProvider.QWEN, base_url=url),
    )
    assert decision.allowed is True
    assert decision.code == "allowed_local"


def test_red_local_org_contour_qwen_allowed_only_when_configured():
    settings = _settings(
        LLMProvider.QWEN, base_url="http://llm.corp.local:8000/v1"
    )
    without = _eval(DataSecurityLevel.RED, settings)
    assert without.allowed is False
    assert without.code == "red_external_forbidden"

    with_local = _eval(DataSecurityLevel.RED, settings, local={"llm.corp.local"})
    assert with_local.allowed is True
    assert with_local.code == "allowed_local"


def test_red_openai_compatible_external_denied():
    decision = _eval(
        DataSecurityLevel.RED,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://api.allowed.ru/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "red_external_forbidden"


def test_red_openai_compatible_even_local_denied():
    """Для red разрешён только локальный qwen; generic openai_compatible — нет."""
    decision = _eval(
        DataSecurityLevel.RED,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="http://localhost:11434/v1"
        ),
    )
    assert decision.allowed is False
    assert decision.code == "red_provider_forbidden"
    assert "красной зоне" in decision.reason


# ---------- yellow ----------


def test_yellow_external_denied_without_anonymization():
    decision = _eval(
        DataSecurityLevel.YELLOW,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://api.allowed.ru/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "yellow_external_not_anonymized"
    assert "жёлтой зоне" in decision.reason


def test_yellow_external_qwen_denied_too():
    decision = _eval(
        DataSecurityLevel.YELLOW,
        _settings(LLMProvider.QWEN, base_url="https://qwen.allowed.ru/v1"),
        external={"qwen.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "yellow_external_not_anonymized"


def test_yellow_local_qwen_allowed():
    decision = _eval(DataSecurityLevel.YELLOW, _settings(LLMProvider.QWEN))
    assert decision.allowed is True
    assert decision.code == "allowed_local"


def test_yellow_local_openai_compatible_allowed():
    decision = _eval(
        DataSecurityLevel.YELLOW,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="http://localhost:11434/v1"
        ),
    )
    assert decision.allowed is True


# ---------- green + allowlist ----------


def test_green_https_allowlisted_allowed():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://api.allowed.ru/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is True
    assert decision.code == "allowed_external_allowlisted"
    assert decision.placement is LLMProviderPlacement.EXTERNAL


def test_green_https_allowlisted_qwen_external_allowed():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(LLMProvider.QWEN, base_url="https://qwen.allowed.ru/v1"),
        external={"qwen.allowed.ru"},
    )
    assert decision.allowed is True


def test_green_http_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="http://api.allowed.ru/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "external_requires_https"


def test_green_foreign_endpoint_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://evil.example.com/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "endpoint_not_allowlisted"


def test_green_empty_allowlist_denies_all_external():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://api.allowed.ru/v1"
        ),
    )
    assert decision.allowed is False
    assert decision.code == "endpoint_not_allowlisted"


def test_green_allowlist_requires_exact_host_not_suffix():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://api.allowed.ru.evil.example/v1",
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "endpoint_not_allowlisted"


def test_green_allowlist_host_case_insensitive():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE, base_url="https://API.Allowed.RU/v1"
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is True


def test_green_local_qwen_allowed():
    decision = _eval(DataSecurityLevel.GREEN, _settings(LLMProvider.QWEN))
    assert decision.allowed is True
    assert decision.code == "allowed_local"


# ---------- неизвестные значения → deny ----------


@pytest.mark.parametrize("level", [None, "", "green", "unknown", 1])
def test_unknown_or_missing_level_denied(level):
    decision = _eval(level, _settings(LLMProvider.QWEN))
    assert decision.allowed is False
    assert decision.code == "unknown_classification"


def test_unknown_provider_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(cast(LLMProvider, "unknown"), base_url="http://localhost/v1"),
    )
    assert decision.allowed is False
    assert decision.code == "unknown_provider"


def test_unknown_placement_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.QWEN,
            base_url="http://localhost:8000/v1",
            placement="cloud",
        ),
    )
    assert decision.allowed is False
    assert decision.code == "unknown_placement"


def test_placement_mismatch_local_declared_external_url_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://api.allowed.ru/v1",
            placement=LLMProviderPlacement.LOCAL,
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is False
    assert decision.code == "placement_mismatch"


def test_placement_mismatch_external_declared_local_url_denied():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.QWEN,
            base_url="http://localhost:8000/v1",
            placement=LLMProviderPlacement.EXTERNAL,
        ),
    )
    assert decision.allowed is False
    assert decision.code == "placement_mismatch"


def test_placement_explicit_external_green_https_allowed():
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(
            LLMProvider.OPENAI_COMPATIBLE,
            base_url="https://api.allowed.ru/v1",
            placement=LLMProviderPlacement.EXTERNAL,
        ),
        external={"api.allowed.ru"},
    )
    assert decision.allowed is True


# ---------- некорректный endpoint → deny ----------


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "   ",
        "not-a-url",
        "ftp://localhost/v1",
        "https://",
        "https://user:pass@localhost/v1",
        "https://localhost/v1?x=1",
        "https://localhost/v1#frag",
    ],
)
def test_invalid_openai_endpoint_denied(url):
    decision = _eval(
        DataSecurityLevel.GREEN,
        _settings(LLMProvider.OPENAI_COMPATIBLE, base_url=url),
    )
    assert decision.allowed is False
    assert decision.code == "invalid_endpoint"


def test_denied_error_carries_code_and_is_both_value_and_provider_error():
    from backend.src.domain.ports.llm_provider import LLMProviderError

    err = LLMPolicyDeniedError("red_external_forbidden", "LLM запрещён: красной зоне")
    assert isinstance(err, LLMProviderError)
    assert isinstance(err, ValueError)
    assert err.code == "red_external_forbidden"
    assert err.policy == "llm_data_security"
