"""Оценка стоимости вызова LLM по конфигурируемой таблице цен (G-B02, FR-9/FR-24).

Реальные тарифы не зашиты: таблица задаётся настройкой `LLM_PRICE_TABLE`
(JSON). Пустая/неизвестная цена или отсутствующие токены → `cost_est=None`,
`cost_status=unknown` (НЕ 0 как факт). Доменный чистый модуль.
"""

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.src.domain.value_objects.enums import LLMCallCostStatus

_COST_QUANT = Decimal("0.000001")


@dataclass(frozen=True)
class LLMPrice:
    """Цена за 1k токенов для пары provider/model."""

    input_per_1k: Decimal
    output_per_1k: Decimal


class LLMCostEstimator:
    """Детерминированная оценка стоимости: Decimal, без float-погрешностей."""

    def __init__(self, prices: dict[str, LLMPrice] | None = None) -> None:
        self._prices = dict(prices or {})

    @classmethod
    def from_json(cls, raw: str | None) -> "LLMCostEstimator":
        """Разобрать JSON `LLM_PRICE_TABLE`; пусто → пустая таблица (unknown)."""
        text = (raw or "").strip()
        if not text:
            return cls()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("LLM_PRICE_TABLE: некорректный JSON") from exc
        return cls.from_mapping(data)

    @classmethod
    def from_mapping(cls, data: Any) -> "LLMCostEstimator":
        """Собрать оценщик из словаря
        `{"provider/model": {"input_per_1k": "0.10", "output_per_1k": "0.30"}}`.
        """
        if not isinstance(data, dict):
            raise ValueError("LLM_PRICE_TABLE: ожидается JSON-объект")
        prices: dict[str, LLMPrice] = {}
        for key, value in data.items():
            if not isinstance(key, str) or "/" not in key:
                raise ValueError(
                    "LLM_PRICE_TABLE: ключ должен быть 'provider/model'"
                )
            if not isinstance(value, dict):
                raise ValueError(
                    "LLM_PRICE_TABLE: значение должно быть объектом с ценами"
                )
            provider, _, model = key.partition("/")
            provider = provider.strip()
            model = model.strip()
            if not provider or not model:
                raise ValueError(
                    "LLM_PRICE_TABLE: ключ должен быть 'provider/model'"
                )
            prices[f"{provider}/{model}"] = LLMPrice(
                input_per_1k=_to_price(value.get("input_per_1k")),
                output_per_1k=_to_price(value.get("output_per_1k")),
            )
        return cls(prices)

    def estimate(
        self,
        *,
        provider: str | None,
        model: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> tuple[Decimal | None, LLMCallCostStatus]:
        """Вернуть `(cost_est, cost_status)`; без цены/токенов — `(None, unknown)`."""
        if not provider or not model:
            return None, LLMCallCostStatus.UNKNOWN
        price = self._prices.get(f"{provider}/{model}")
        if price is None:
            return None, LLMCallCostStatus.UNKNOWN
        if input_tokens is None or output_tokens is None:
            return None, LLMCallCostStatus.UNKNOWN
        if input_tokens < 0 or output_tokens < 0:
            return None, LLMCallCostStatus.UNKNOWN
        cost = (
            Decimal(input_tokens) * price.input_per_1k
            + Decimal(output_tokens) * price.output_per_1k
        ) / Decimal(1000)
        return cost.quantize(_COST_QUANT), LLMCallCostStatus.KNOWN


def _to_price(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(
            "LLM_PRICE_TABLE: цена задаётся числом или строкой Decimal"
        )
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("LLM_PRICE_TABLE: некорректная цена") from exc
    if not price.is_finite() or price < 0:
        raise ValueError("LLM_PRICE_TABLE: цена должна быть >= 0")
    return price
