"""Доменные value-объекты pull-контрактов К3/К4/К5 (шаг 5.3).

Чистый stdlib (dataclass'ы): никаких fastapi/sqlalchemy/pydantic.
Факты — неизменяемые снимки ответа СОД; идентификатор обмена — только
`external_id`, внутренние UUID сюда не попадают (§4 плана).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    PresentationOutcomeStatus,
    SpineContract,
)

PULL_STATUS_OK = "ok"
PULL_STATUS_DUPLICATE = "duplicate"
PULL_STATUS_REJECTED = "rejected"
#: Вызов дошёл до СОД, но источника там нет (404, §2.3): это не отказ данных,
#: а честное «не найдено» — приёмник обязан отличать его от `rejected`.
PULL_STATUS_NOT_FOUND = "not_found"
#: Вызов не состоялся (транспорт, таймаут, недоступность СОД): применение не
#: начиналось, но строка журнала с причиной пишется как на любой исход.
PULL_STATUS_UNAVAILABLE = "unavailable"


@dataclass
class K3IncrementFact:
    """Факт К3: статус комплекта и покрытые элементы состава."""

    external_id: str
    status: IncrementStatus
    status_changed_at: datetime | None = None
    backlog_item_external_ids: list[str] = field(default_factory=list)


@dataclass
class K4IncrementNorm:
    """Факт К4: принятые нормо-часы по комплекту."""

    external_id: str
    norm_hours_accepted: Decimal


@dataclass
class K4BurnupSection:
    """Факт К4: burn-up по разделу ПП № 87."""

    section_code: str
    accepted_norm_hours: Decimal
    total_norm_hours: Decimal


@dataclass
class K5Remark:
    """Замечание предъявления (факт СОД, без правок).

    `severity` — строка: `blocking`/`major`/`minor` (контракт Ф3.3 payload
    не зафиксирован → PG-тип не вводим преждевременно).
    """

    formulation: str
    severity: str
    external_id: str | None = None
    section_code: str | None = None
    due_date: date | None = None


@dataclass
class K5Presentation:
    """Факт К5: протокол предъявления комплекта."""

    external_id: str
    outcome: PresentationOutcomeStatus
    increment_external_id: str | None = None
    presented_at: datetime | None = None
    remarks: list[K5Remark] = field(default_factory=list)
    backlog_item_external_ids: list[str] = field(default_factory=list)


@dataclass
class K3PullResult:
    """Результат pull К3 (статусы комплектов)."""

    status: str
    contract: SpineContract = SpineContract.K3
    increments: list[K3IncrementFact] = field(default_factory=list)
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


@dataclass
class K4PullResult:
    """Результат pull К4 (скорость и прогноз)."""

    status: str
    contract: SpineContract = SpineContract.K4
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


@dataclass
class K5PullResult:
    """Результат pull К5 (исходы предъявлений)."""

    status: str
    contract: SpineContract = SpineContract.K5
    presentations: list[K5Presentation] = field(default_factory=list)
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None
