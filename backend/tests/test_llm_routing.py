"""Тесты чистой политики светофора LLM (T16, R1).

Матрица «уровень проекта × провайдер»: локальные (QWEN, MOCK) разрешены на
любом уровне; внешний (OPENAI_COMPATIBLE) на yellow/red запрещён (ОВ-1).
"""

from typing import cast

import pytest

from backend.src.domain.services.llm_routing import (
    LLMCallReason,
    LLMRoutingRefusal,
    route_llm,
)
from backend.src.domain.value_objects.enums import DataSecurityLevel, LLMProvider


@pytest.mark.parametrize(
    ("level", "provider", "reason"),
    [
        (DataSecurityLevel.GREEN, LLMProvider.QWEN, None),
        (DataSecurityLevel.GREEN, LLMProvider.OPENAI_COMPATIBLE, None),
        (DataSecurityLevel.YELLOW, LLMProvider.QWEN, None),
        (
            DataSecurityLevel.YELLOW,
            LLMProvider.OPENAI_COMPATIBLE,
            LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN,
        ),
        (DataSecurityLevel.RED, LLMProvider.QWEN, None),
        (
            DataSecurityLevel.RED,
            LLMProvider.OPENAI_COMPATIBLE,
            LLMCallReason.RED_EXTERNAL_FORBIDDEN,
        ),
    ],
)
def test_route_llm_matrix(level, provider, reason):
    """B1: матрица 3×2 (QWEN/OPENAI_COMPATIBLE) — allowed и reason по таблице."""
    decision = route_llm(level, provider)

    if reason is None:
        assert decision.allowed is True
        assert decision.reason is None
        assert decision.message is None
    else:
        assert decision.allowed is False
        assert decision.reason is reason
        assert decision.message


@pytest.mark.parametrize("level", list(DataSecurityLevel))
def test_route_llm_mock_allowed_on_every_level(level):
    """B1: MOCK — локальный (в процессе backend), разрешён на любом уровне."""
    decision = route_llm(level, LLMProvider.MOCK)

    assert decision.allowed is True
    assert decision.reason is None


def test_route_llm_yellow_external_message():
    """ОВ-1: текст отказа yellow × внешний объясняет запрет обезличивания."""
    decision = route_llm(DataSecurityLevel.YELLOW, LLMProvider.OPENAI_COMPATIBLE)

    assert decision.allowed is False
    assert "жёлтой зоне" in (decision.message or "")
    assert "обезличивания" in (decision.message or "")


def test_route_llm_red_external_message():
    decision = route_llm(DataSecurityLevel.RED, LLMProvider.OPENAI_COMPATIBLE)

    assert decision.allowed is False
    assert "красной зоне" in (decision.message or "")


def test_route_llm_unknown_provider_raises():
    """Защита от значений, попавших через cast: явный ValueError, не отказ."""
    with pytest.raises(ValueError, match="Неизвестный LLM-провайдер"):
        route_llm(DataSecurityLevel.GREEN, cast(LLMProvider, "unknown"))


def test_routing_refusal_is_value_error_with_reason():
    """LLMRoutingRefusal — наследник ValueError (совместимость RULES §12.5.6)."""
    refusal = LLMRoutingRefusal(
        LLMCallReason.RED_EXTERNAL_FORBIDDEN,
        "LLM запрещён: проект в красной зоне (data_security_level=red)",
    )

    assert isinstance(refusal, ValueError)
    assert refusal.reason is LLMCallReason.RED_EXTERNAL_FORBIDDEN
    assert "красной зоне" in str(refusal)
