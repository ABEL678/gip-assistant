"""Чистая политика светофора «уровень проекта × провайдер LLM» (T16).

ОВ-1: до отдельной спецификации обезличивания `yellow × внешний LLM`
запрещён — отказ без фолбэка (`yellow_external_forbidden`).
"""

from dataclasses import dataclass
from enum import StrEnum

from backend.src.domain.value_objects.enums import DataSecurityLevel, LLMProvider


class LLMCallReason(StrEnum):
    """Коды причин исхода вызова LLM (не PG-enum; в БД — String(64))."""

    YELLOW_EXTERNAL_FORBIDDEN = "yellow_external_forbidden"
    RED_EXTERNAL_FORBIDDEN = "red_external_forbidden"
    SETTINGS_UNAVAILABLE = "settings_unavailable"
    ADAPTER_UNAVAILABLE = "adapter_unavailable"
    PROVIDER_ERROR = "provider_error"


_ALLOWED: dict[DataSecurityLevel, frozenset[LLMProvider]] = {
    DataSecurityLevel.GREEN: frozenset(
        {LLMProvider.QWEN, LLMProvider.MOCK, LLMProvider.OPENAI_COMPATIBLE}
    ),
    DataSecurityLevel.YELLOW: frozenset({LLMProvider.QWEN, LLMProvider.MOCK}),
    DataSecurityLevel.RED: frozenset({LLMProvider.QWEN, LLMProvider.MOCK}),
}

_KNOWN_PROVIDERS = frozenset(LLMProvider)

_REFUSAL_MESSAGES: dict[tuple[DataSecurityLevel, LLMProvider], str] = {
    (
        DataSecurityLevel.YELLOW,
        LLMProvider.OPENAI_COMPATIBLE,
    ): (
        "LLM запрещён: проект в жёлтой зоне (data_security_level=yellow), "
        "внешний провайдер openai_compatible не допускается до утверждения "
        "механики обезличивания"
    ),
    (
        DataSecurityLevel.RED,
        LLMProvider.OPENAI_COMPATIBLE,
    ): (
        "LLM запрещён: проект в красной зоне (data_security_level=red), "
        "внешний провайдер openai_compatible не допускается"
    ),
}


@dataclass(frozen=True)
class LLMRoutingDecision:
    """Решение светофора: разрешено ли вызывать провайдера на уровне проекта."""

    allowed: bool
    reason: LLMCallReason | None = None
    message: str | None = None


# Имя закреплено спекой T16 (`LLMRoutingRefusal`), поэтому N818 не применяем.
class LLMRoutingRefusal(ValueError):  # noqa: N818
    """Отказ светофора.

    Наследник ValueError — совместимость с существующим ожиданием теста
    `red × cloud` и с правилом RULES §12.5.6 (отказ — ValueError).
    """

    def __init__(self, reason: LLMCallReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def route_llm(level: DataSecurityLevel, provider: LLMProvider) -> LLMRoutingDecision:
    """Чистая функция маршрутизации `(DataSecurityLevel, LLMProvider)`.

    Без I/O, настроек и логгера; детерминирована.
    """
    if provider not in _KNOWN_PROVIDERS:
        raise ValueError(f"Неизвестный LLM-провайдер: {provider}")
    if provider in _ALLOWED[level]:
        return LLMRoutingDecision(allowed=True)
    if level is DataSecurityLevel.YELLOW:
        reason = LLMCallReason.YELLOW_EXTERNAL_FORBIDDEN
    else:
        reason = LLMCallReason.RED_EXTERNAL_FORBIDDEN
    return LLMRoutingDecision(
        allowed=False,
        reason=reason,
        message=_REFUSAL_MESSAGES[(level, provider)],
    )
