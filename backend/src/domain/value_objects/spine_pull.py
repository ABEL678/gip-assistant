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
#: Конверт содержит **часть** факта: СОД сам пометил данные как неполные или
#: приблизительные (`not_implemented`, `approximation`). Не «ok»: потребитель
#: обязан показать оговорку, а не выдать частичное за полный факт.
PULL_STATUS_PARTIAL = "partial"
#: Конверт пришёл, но факта в нём нет (ни burn-up, ни чисел) либо СОД прямо
#: сообщил `not_implemented`. Честное «данных ещё нет» вместо пустого «ok»
#: (дефект «молча пустая панель», аудит 2026-12-15).
PULL_STATUS_NOT_READY = "not_ready"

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


@dataclass(frozen=True)
class SpineNotImplementedItem:
    """Строка `not_implemented[]` конверта К4/К5 (контракт §4.1/§4.2).

    Означает «объявлено предметом обмена, но не отдаётся»: величины в снимке
    нет вовсе, и достраивать её приёмнику запрещено (§4.3 п. 5).
    """

    field: str
    reason: str | None = None


@dataclass(frozen=True)
class K4SpeedSummary:
    """`summary` снимка К4 ред. 2.7 (§4.1): сводка этапа и база расчёта.

    `approximation` — единственный машинно-читаемый признак того, что
    `norm_hours_cycles_with_acceptance` — объём циклов **с приёмкой**, а не
    принятые нормо-часы (§4.5): показывать его как «принятые нормо-часы»
    запрещено.
    """

    approximation: bool = False
    basis: str | None = None
    cycles_total: int | None = None
    cycles_accepted: int | None = None
    increments_count: int | None = None
    accepted_increments_count: int | None = None
    unassigned_cycles: int | None = None
    norm_hours_cycles_with_acceptance: Decimal | None = None
    #: `None` — принятых циклов нет (§4.5): `"0.00"` означал бы «мгновенно».
    norm_hours_per_accepted_cycle: Decimal | None = None


@dataclass(frozen=True)
class K4CycleRow:
    """Строка `cycles[]` снимка К4 ред. 2.7 (§4.1).

    `wave_id` — непрозрачный ключ: выводить из него семантику запрещено,
    человекочитаемый адрес — `wave_number`.
    """

    wave_id: int | None = None
    wave_number: int | None = None
    wave_status: str | None = None
    increments_count: int | None = None
    accepted_increments_count: int | None = None
    tasks_count: int | None = None
    norm_hours: Decimal | None = None
    is_accepted: bool | None = None
    norm_hours_cycles_with_acceptance: Decimal | None = None


#: Состояния полноты снимка К4. Схемы §4.1/§4.2 ред. 2.7 — действующая
#: редакция контракта; прежняя форма конверта поддерживается по §4.3 п. 6,
#: поэтому набор состояний — про наличие/отсутствие данных, а не про набор
#: ключей одного издания.
K4_STATE_COMPLETE = "complete"
K4_STATE_PARTIAL = "partial"
K4_STATE_EMPTY = "empty"
K4_STATE_NOT_IMPLEMENTED = "not_implemented"

#: Состояниям без полного факта соответствует pull-статус, отличный от `ok`.
K4_PULL_STATUS_BY_STATE: dict[str, str] = {
    K4_STATE_COMPLETE: PULL_STATUS_OK,
    K4_STATE_PARTIAL: PULL_STATUS_PARTIAL,
    K4_STATE_EMPTY: PULL_STATUS_NOT_READY,
    K4_STATE_NOT_IMPLEMENTED: PULL_STATUS_NOT_READY,
}


@dataclass(frozen=True)
class K4Completeness:
    """Чего в К4-конверте не хватает и что СОД об этом сказал.

    Объект описывает **наблюдение**, а не контракт: `missing` — имена
    отсутствующих групп данных, `reason` — человекочитаемая причина,
    `markers` — маркеры ответа как есть (`not_implemented`/`approximation`/
    `basis` любой формы). Схема ред. 2.7 — действующая (§4.1); пустой
    `not_implemented[]` означает «весь предмет отдаётся», а не частичность.

    Args:
        state: Одно из `K4_STATE_*`.
        reason: Причина для человека (пустая — причина не сообщалась).
        markers: Нормализованные маркеры конверта (`{}` — маркеров нет).
        missing: Группы данных, которых не было в конверте.
    """

    state: str
    reason: str | None = None
    markers: dict[str, Any] = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    #: Имена величин из `not_implemented[]` конверта (К4/К5, §4.1/§4.2).
    #: Пусто — «весь предмет обмена отдаётся» либо конверт старой формы.
    not_implemented_fields: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        """Полноценный факт: только он имеет право выглядеть как успех."""
        return self.state == K4_STATE_COMPLETE

    @property
    def not_implemented(self) -> bool:
        """СОД сам объявил контракт нереализованным на своей стороне."""
        return "not_implemented" in self.markers

    @property
    def approximation(self) -> str | None:
        """Текст оговорки о приблизительности (`None` — оговорки нет).

        Маркер мог прийти без пояснения (`approximation: true`) — тогда
        возвращается нейтральный текст: факт оговорки важнее её формулировки.
        """
        if "approximation" not in self.markers:
            return None
        return self.markers.get("approximation") or (
            "данные приблизительные (пояснение СОД не передал)"
        )

    @property
    def basis(self) -> str | None:
        """На чём СОД построил числа (`None` — не сообщал)."""
        if "basis" not in self.markers:
            return None
        return self.markers.get("basis") or "основание не указано СОД"

    def as_dict(self) -> dict[str, Any]:
        """Представление для JSONB-снимка pull (то, что прочтёт UI)."""
        return {
            "state": self.state,
            "reason": self.reason,
            "not_implemented": self.not_implemented,
            #: Имена величин из `not_implemented[]` (§4.1): что СОД объявил
            #: неотдаваемым. Показывается человеку, снимок не отклоняет.
            "not_implemented_fields": list(self.not_implemented_fields),
            "approximation": self.approximation,
            "basis": self.basis,
            "missing": list(self.missing),
        }


#: Полнота снимка К5 по тому же стандарту, что у К4: набор полей, правила
#: чтения маркеров и представление для JSONB не зависят от контракта, поэтому
#: класс общий — второе имя нужно только ради читаемости типов К5.
K5Completeness = K4Completeness


@dataclass
class K5Remark:
    """Замечание предъявления (факт СОД, без правок).

    `severity` — строка: `blocking`/`major`/`minor` (контракт ред. 2.7
    фиксирует `blocking`/`minor`; `major` оставлен для совместимости).
    `is_open` — открыто ли замечание (`False` — снято/аннулировано);
    `None` — СОД признак не передал, и «снято» из этого не выводится (§4.2).
    """

    formulation: str
    severity: str
    external_id: str | None = None
    section_code: str | None = None
    due_date: date | None = None
    is_open: bool | None = None


@dataclass
class K5PresentationIncrement:
    """Комплект внутри протокола К5 (§4.2, `presentations[].increments[]`).

    `outcome` — `None`, когда исход ещё не записан: пустая строка вместо
    `None` запрещена контрактом, поэтому «нет исхода» и «пустое значение»
    здесь не сливаются.
    """

    external_id: str
    name: str | None = None
    outcome: PresentationOutcomeStatus | None = None
    set_status: str | None = None


@dataclass
class K5Presentation:
    """Факт К5: протокол предъявления комплекта."""

    external_id: str
    outcome: PresentationOutcomeStatus
    increment_external_id: str | None = None
    presented_at: datetime | None = None
    remarks: list[K5Remark] = field(default_factory=list)
    backlog_item_external_ids: list[str] = field(default_factory=list)
    #: Номер протокола в проекте (§4.2) — человекочитаемый адрес строки.
    number: int | None = None
    #: Объявленное СОД состояние комплектов протокола (§4.4): `A`/`B`/`C`/
    #: `under_review`/`annulled`; `None` — статуса нет («молчание источника»).
    set_status: str | None = None
    #: Состав протокола. Пусто — состав этим ответом не передан.
    increments: list[K5PresentationIncrement] = field(default_factory=list)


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
    """Результат pull К4 (скорость и прогноз).

    `status` различает `ok` (полный факт), `partial` (часть факта/оговорка
    СОД) и `not_ready` (данных нет). `completeness` объясняет причину —
    без неё пустая панель снова стала бы «молча пустой».
    """

    status: str
    contract: SpineContract = SpineContract.K4
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None
    #: Полнота снимка (состояние, причина, маркеры СОД).
    completeness: K4Completeness | None = None


#: Состояния полноты снимка К5 — тот же словарь, что у К4: перечень полей
#: конверта К5 контрактом не enumerated (ред. 2.7 не ратифицирована), поэтому
#: состояние описывает **наблюдение** («есть факт / часть / пусто / не
#: реализовано»), а не конкретный набор ключей ответа.
K5_STATE_COMPLETE = K4_STATE_COMPLETE
K5_STATE_PARTIAL = K4_STATE_PARTIAL
K5_STATE_EMPTY = K4_STATE_EMPTY
K5_STATE_NOT_IMPLEMENTED = K4_STATE_NOT_IMPLEMENTED

#: Pull-статус по состоянию К5: неполный/пустой конверт не отвечает `ok`
#: (то же правило, что у К4, — пустота не выдаётся за успешный факт).
K5_PULL_STATUS_BY_STATE: dict[str, str] = dict(K4_PULL_STATUS_BY_STATE)


@dataclass
class K5PullResult:
    """Результат pull К5 (исходы предъявлений).

    Как и у К4, `status` различает `ok` (полный факт), `partial` (часть
    факта/оговорка СОД) и `not_ready` (данных нет): пустой конверт К5 больше
    не выглядит успехом, а `completeness` объясняет причину человеку.
    """

    status: str
    contract: SpineContract = SpineContract.K5
    presentations: list[K5Presentation] = field(default_factory=list)
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None
    #: Полнота снимка (состояние, причина, маркеры СОД).
    completeness: K5Completeness | None = None
