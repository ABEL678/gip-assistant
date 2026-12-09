"""Разбор и валидация ответов СОД для pull К3/К4/К5 (шаг 5.3).

Чистые функции без БД: тело ответа → доменные факты. Любое нарушение
контракта поднимает `PullValidationError` — вызывающий превращает его в
`rejected` без частичной записи (план 5.3 §2.2 п. 7).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    PresentationOutcomeStatus,
)
from backend.src.domain.value_objects.spine_pull import (
    K3IncrementFact,
    K4BurnupSection,
    K4IncrementNorm,
    K5Presentation,
    K5Remark,
)

MAX_ID_LEN = 200


class PullValidationError(ValueError):
    """Ответ СОД не соответствует контракту (весь ответ отклоняется)."""


@dataclass
class K4Snapshot:
    """Разобранный снимок К4 (скорость и прогноз)."""

    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    burnup: list[K4BurnupSection] = field(default_factory=list)
    increments: list[K4IncrementNorm] = field(default_factory=list)
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None


def _require_str(value: Any, field_name: str, *, max_len: int = MAX_ID_LEN) -> str:
    text = str(value).strip() if value is not None else ""
    if not text:
        raise PullValidationError(f"{field_name}: пустое значение")
    if len(text) > max_len:
        raise PullValidationError(
            f"{field_name}: длиннее {max_len} символов"
        )
    return text


def _optional_str(value: Any, *, max_len: int = 500) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:max_len]


def _parse_datetime(value: Any, field_name: str) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time(), tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as err:
        raise PullValidationError(
            f"{field_name}: не дата-время ({value!r})"
        ) from err
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _parse_date(value: Any, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as err:
        raise PullValidationError(f"{field_name}: не дата ({value!r})") from err


def _parse_decimal(
    value: Any, field_name: str, *, allow_negative: bool = False
) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as err:
        raise PullValidationError(
            f"{field_name}: не число ({value!r})"
        ) from err
    if not parsed.is_finite():
        raise PullValidationError(f"{field_name}: не число ({value!r})")
    if not allow_negative and parsed < 0:
        raise PullValidationError(f"{field_name}: отрицательное значение")
    return parsed


def _parse_int(value: Any, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError) as err:
        raise PullValidationError(
            f"{field_name}: не целое число ({value!r})"
        ) from err
    if not -32768 <= parsed <= 32767:
        raise PullValidationError(f"{field_name}: вне диапазона SmallInteger")
    return parsed


def _require_list(body: dict[str, Any], key: str) -> list[Any]:
    value = body.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise PullValidationError(f"{key}: ожидался список")
    return value


def _require_dict(body: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise PullValidationError(f"{key}: ожидался объект")
    return value


def _str_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise PullValidationError(f"{field_name}: ожидался список строк")
    result: list[str] = []
    for element in value:
        text = _require_str(element, field_name, max_len=MAX_ID_LEN)
        result.append(text)
    return result


def parse_k3(body: dict[str, Any]) -> list[K3IncrementFact]:
    """Разобрать `increments` ответа К3 (статусы комплектов)."""
    facts: list[K3IncrementFact] = []
    for index, raw in enumerate(_require_list(body, "increments")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"increments[{index}]: ожидался объект")
        external_id = _require_str(raw.get("external_id"), "increments.external_id")
        status_raw = _require_str(raw.get("status"), "increments.status")
        try:
            status = IncrementStatus(status_raw)
        except ValueError as err:
            raise PullValidationError(
                f"increments[{index}].status: неизвестный статус {status_raw!r}"
            ) from err
        facts.append(
            K3IncrementFact(
                external_id=external_id,
                status=status,
                status_changed_at=_parse_datetime(
                    raw.get("status_changed_at"), "increments.status_changed_at"
                ),
                backlog_item_external_ids=_str_list(
                    raw.get("backlog_item_external_ids"),
                    "increments.backlog_item_external_ids",
                ),
            )
        )
    return facts


def parse_k4(body: dict[str, Any]) -> K4Snapshot:
    """Разобрать снимок К4 (burn-up, нормо-часы, прогноз, отклонение)."""
    snapshot = K4Snapshot()
    forecast = _require_dict(body, "forecast")
    if forecast is not None:
        snapshot.forecast_acceptance_date = _parse_date(
            forecast.get("acceptance_date"), "forecast.acceptance_date"
        )
        snapshot.forecast_generated_at = _parse_datetime(
            forecast.get("generated_at"), "forecast.generated_at"
        )
    for index, raw in enumerate(_require_list(body, "burnup")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"burnup[{index}]: ожидался объект")
        accepted = _parse_decimal(
            raw.get("accepted_norm_hours"), f"burnup[{index}].accepted_norm_hours"
        )
        total = _parse_decimal(
            raw.get("total_norm_hours"), f"burnup[{index}].total_norm_hours"
        )
        snapshot.burnup.append(
            K4BurnupSection(
                section_code=_require_str(
                    raw.get("section_code"), f"burnup[{index}].section_code"
                ),
                accepted_norm_hours=accepted or Decimal("0"),
                total_norm_hours=total or Decimal("0"),
            )
        )
    for index, raw in enumerate(_require_list(body, "increments")):
        if not isinstance(raw, dict):
            raise PullValidationError(f"increments[{index}]: ожидался объект")
        accepted = _parse_decimal(
            raw.get("norm_hours_accepted"),
            f"increments[{index}].norm_hours_accepted",
        )
        snapshot.increments.append(
            K4IncrementNorm(
                external_id=_require_str(
                    raw.get("external_id"), f"increments[{index}].external_id"
                ),
                norm_hours_accepted=accepted or Decimal("0"),
            )
        )
    snapshot.norm_hours_accepted = _parse_decimal(
        body.get("norm_hours_accepted"), "norm_hours_accepted"
    )
    snapshot.norm_hours_total = _parse_decimal(
        body.get("norm_hours_total"), "norm_hours_total"
    )
    snapshot.plan_deviation_norm_hours = _parse_decimal(
        body.get("plan_deviation_norm_hours"),
        "plan_deviation_norm_hours",
        allow_negative=True,
    )
    snapshot.plan_deviation_days = _parse_int(
        body.get("plan_deviation_days"), "plan_deviation_days"
    )
    return snapshot


def parse_k5(
    body: dict[str, Any],
) -> tuple[list[K5Presentation], list[str]]:
    """Разобрать `presentations` ответа К5.

    Неизвестная `severity` **не** отклоняет факт: трактуется как `minor`
    плюс диагностика (факты СОД не теряем). Неизвестный `outcome` — отказ.
    """
    diagnostics: list[str] = []
    presentations: list[K5Presentation] = []
    for index, raw in enumerate(_require_list(body, "presentations")):
        if not isinstance(raw, dict):
            raise PullValidationError(
                f"presentations[{index}]: ожидался объект"
            )
        external_id = _require_str(
            raw.get("external_id"), f"presentations[{index}].external_id"
        )
        outcome_raw = _require_str(
            raw.get("outcome"), f"presentations[{index}].outcome"
        )
        try:
            outcome = PresentationOutcomeStatus(outcome_raw)
        except ValueError as err:
            raise PullValidationError(
                f"presentations[{index}].outcome: неизвестный исход "
                f"{outcome_raw!r}"
            ) from err
        remarks: list[K5Remark] = []
        for remark_index, remark in enumerate(
            _require_list(raw, "remarks")
        ):
            if not isinstance(remark, dict):
                raise PullValidationError(
                    f"presentations[{index}].remarks[{remark_index}]: "
                    "ожидался объект"
                )
            severity = (
                str(remark.get("severity") or "").strip().lower()
            )
            if severity not in {"blocking", "major", "minor"}:
                diagnostics.append(
                    f"протокол {external_id}: неизвестная severity "
                    f"{severity!r} → трактуется как minor"
                )
                severity = "minor"
            remarks.append(
                K5Remark(
                    formulation=_optional_str(
                        remark.get("formulation"), max_len=1000
                    )
                    or "",
                    severity=severity,
                    external_id=_optional_str(
                        remark.get("external_id"), max_len=MAX_ID_LEN
                    ),
                    section_code=_optional_str(
                        remark.get("section_code"), max_len=50
                    ),
                    due_date=_parse_date(
                        remark.get("due_date"),
                        f"presentations[{index}].remarks.due_date",
                    ),
                )
            )
        presentations.append(
            K5Presentation(
                external_id=external_id,
                outcome=outcome,
                increment_external_id=_optional_str(
                    raw.get("increment_external_id"), max_len=MAX_ID_LEN
                ),
                presented_at=_parse_datetime(
                    raw.get("presented_at"),
                    f"presentations[{index}].presented_at",
                ),
                remarks=remarks,
                backlog_item_external_ids=_str_list(
                    raw.get("backlog_item_external_ids"),
                    f"presentations[{index}].backlog_item_external_ids",
                ),
            )
        )
    return presentations, diagnostics


def new_request_id() -> str:
    """Идентификатор корреляции вызова (в журнал, не в payload)."""
    return uuid.uuid4().hex
