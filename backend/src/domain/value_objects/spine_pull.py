"""Доменные value-объекты pull-контрактов К3/К4/К5 (шаг 5.3).

Чистый stdlib (dataclass'ы): никаких fastapi/sqlalchemy/pydantic.
Факты — неизменяемые снимки ответа СОД; идентификатор обмена — только
`external_id`, внутренние UUID сюда не попадают (§4 плана).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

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

#: Состояние раздела в строке `section_coverage[]` К3 (§5.8.1). Значения —
#: дословно §5.8.1 ред. 2.6; здесь, а не в `enums.SectionState`: у К0-a
#: (`SectionState`) перечисление своё и остаётся двухэлементным.
K3_SECTION_STATE_ACTIVE = "active"
K3_SECTION_STATE_ARCHIVED = "archived"
#: К3-4 вариант (б): третье состояние — раздела **нет** в актуальном составе
#: проекта. СОД отдаёт его вместо прежней подстановки `archived`, чтобы не
#: сообщать состояние, которого не наблюдал (§2.3, «честное отсутствие»).
K3_SECTION_STATE_MISSING = "missing"

#: Тип для аннотаций: известные значения К3. Рантайм-приём шире (см.
#: `KNOWN_K3_SECTION_STATES`) — неизвестное значение не теряется.
K3SectionState = Literal["active", "archived", "missing"]

#: Все известные состояния. Расширять при появлении нового значения в
#: контракте; значение вне набора принимается как есть с диагностикой.
KNOWN_K3_SECTION_STATES: frozenset[str] = frozenset(
    {
        K3_SECTION_STATE_ACTIVE,
        K3_SECTION_STATE_ARCHIVED,
        K3_SECTION_STATE_MISSING,
    }
)


@dataclass
class K3IncrementFact:
    """Факт К3: статус комплекта и покрытые элементы состава."""

    external_id: str
    status: IncrementStatus
    status_changed_at: datetime | None = None
    backlog_item_external_ids: list[str] = field(default_factory=list)


@dataclass
class K3SectionCoverage:
    """Строка `section_coverage[]` контракта К3 (§5.8.1, ред. 2.6).

    `section_state` — строка, а не enum: известные значения заданы
    `K3SectionState` (`active`/`archived`/`missing`), но неизвестное значение
    не должно терять факт покрытия — оно сохраняется как есть и уходит в
    диагностику (тот же приём, что у `severity` в К5). Разбор — через
    `KNOWN_K3_SECTION_STATES` и свойства ниже, не сравнением литералов на
    местах.
    """

    code: str
    section_state: str
    waves_count: int
    increments_count: int
    accepted_count: int
    has_gap: bool

    @property
    def section_state_known(self) -> bool:
        """Состояние входит в известные §5.8.1 (иное — сохранено как есть)."""
        return self.section_state in KNOWN_K3_SECTION_STATES

    @property
    def section_is_missing(self) -> bool:
        """К3-4 (б): раздела нет в составе проекта — не «архив»."""
        return self.section_state == K3_SECTION_STATE_MISSING

    @property
    def section_is_archived(self) -> bool:
        """Раздел есть в проекте, но архивирован (факт наблюдаем)."""
        return self.section_state == K3_SECTION_STATE_ARCHIVED

    def as_dict(self) -> dict[str, Any]:
        """Строка для JSONB-снимка: ровно поля §5.8.1, без производных."""
        return {
            "code": self.code,
            "section_state": self.section_state,
            "waves_count": self.waves_count,
            "increments_count": self.increments_count,
            "accepted_count": self.accepted_count,
            "has_gap": self.has_gap,
        }


@dataclass
class K3Coverage:
    """Отчёт о покрытии разделов ответа К3 (§5.8, ред. 2.1).

    Чистый снимок факта: ничего не считает и не достраивает. Смысл полей:

    - `coverage_applied` — у этапа задан `section_scope`, покрытие считается;
    - `section_scope` — **эхо применённой** области (`null` — этап по всем
      разделам); ГИП видит, что СОД применил, а не что он отправил;
    - `section_coverage` — строки §5.8.1 (`null` при `coverage_applied=false`);
    - `uncovered_sections` — коды разделов области, у которых `has_gap=true`;
    - `out_of_scope_waves` — циклы этапа вне объявленной области (диагностика).
    """

    coverage_applied: bool
    section_scope: list[str] | None = None
    section_coverage: list[K3SectionCoverage] | None = None
    uncovered_sections: list[str] = field(default_factory=list)
    out_of_scope_waves: int = 0
    diagnostics: list[str] = field(default_factory=list)

    @property
    def gapped_codes(self) -> list[str]:
        """Коды строк с `has_gap=true` — источник непокрытых разделов."""
        return [
            row.code
            for row in (self.section_coverage or [])
            if row.has_gap
        ]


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
    """Результат pull К3 (статусы комплектов + отчёт о покрытии, §5.8)."""

    status: str
    contract: SpineContract = SpineContract.K3
    increments: list[K3IncrementFact] = field(default_factory=list)
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None
    #: Отчёт о покрытии разделов; `None` — СОД его не передал (§5.8).
    coverage: K3Coverage | None = None
    #: Версия снимка покрытия `<schema>.<hash12>`; `None` — снимка нет.
    coverage_version: str | None = None
    #: `True` — снимок покрытия записан этим вызовом (новый факт).
    coverage_stored: bool = False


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
