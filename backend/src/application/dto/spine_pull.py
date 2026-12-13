"""DTO pull-контрактов К3/К4/К5 и приёма фактов (шаг 5.3).

Правило §0.3 п. 2 / §4 плана: внутренние UUID **не** выходят в ответах pull
и в payload обмена — идентификатор обмена только `external_id`.
Чтение ГИП-интерфейса (`release_stage.py`) UUID содержит: это URL интерфейса,
а не обмен с СОД.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.src.application.dto.decision import DecisionRead
from backend.src.application.dto.spine import SpineCallLogRead
from backend.src.domain.value_objects.enums import (
    ExternalIdSource,
    IncrementStatus,
    PresentationOutcomeStatus,
    RfiState,
    SpineContract,
)


class SpinePullRequest(BaseModel):
    """Тело запроса pull (действие ГИПа)."""

    release_stage_id: UUID


class SpineK0SectionsPullRequest(BaseModel):
    """Тело запроса pull состава разделов проекта (К0-a, действие ГИПа).

    Периметр задаёт **адрес**: `/api/spine/projects/{project_code}/pull/k0-sections`
    (вариант A смены адресации), гвард изоляции разрешает владельца по коду из
    пути. Поле `project_code` в теле избыточно и оставлено необязательным
    только ради уже развёрнутых клиентов; если оно передано, оно обязано
    совпасть с путём, иначе роут отвечает `400` (два периметра в одном
    запросе недопустимы).
    """

    project_code: str | None = Field(default=None, max_length=100)


class SpineK0PresetPullRequest(BaseModel):
    """Тело запроса пресета-образца (К0-b): пара «стадия + тип объекта» (§3.3).

    Пара, а не одна стадия: матрица СОД — `PRESETS[(stage, object_type)]`.
    Тип объекта задаётся явно, потому что у проекта ГИПа он может быть ещё
    неизвестен (К0-a не применялся или СОД его не сообщил).
    """

    stage: str = Field(min_length=1, max_length=10)
    object_type: str = Field(min_length=1, max_length=20)


class SpineK0SectionsPullResult(BaseModel):
    """Ответ pull К0-a: счётчики применения зеркала, без UUID и без id БД.

    `status`: `ok`, `duplicate`, `rejected` (отказ до записи), `skipped`
    (зеркало/спайн не сконфигурированы), `not_found` (в СОД нет состава
    проекта, 404) и `unavailable` (вызов не состоялся).
    `object_type` — тип объекта проекта после применения; `null` значит
    «СОД его не сообщил»: состав применён, пресет по проекту недоступен.
    `object_type_source` — кем задан тип объекта (`sod`/`gip`, §3.1) или
    `null`, если СОД признак не сообщал.
    `stage` — стадия проекта после применения (`PP`/`PD`/`RD`): значение
    снимка СОД (§3.1, §8 Г4/Г5). `stage_changed` — менялась ли стадия этим
    применением. Поля аддитивны: старые потребители их просто не читают.
    """

    status: Literal[
        "ok", "duplicate", "rejected", "skipped", "not_found", "unavailable"
    ]
    contract: SpineContract
    project_code: str
    object_type: str | None = None
    object_type_source: str | None = None
    stage: str | None = None
    stage_changed: bool = False
    created: int = 0
    updated: int = 0
    archived: int = 0
    orphan_referenced: int = 0
    diagnostics: list[str] = Field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


class SpineK0PresetSectionRead(BaseModel):
    """Строка пресета-образца К0-b в ответе роута (§3.3)."""

    code: str
    name: str
    order: int
    parent_code: str | None = None
    canonical_mark: str | None = None
    note: str | None = None


class SpineK0PresetPullResult(BaseModel):
    """Ответ pull К0-b: разобранный пресет-образец либо отказ.

    К0-b — образец, а не правда проекта: запись в БД не выполняется (§3.3).
    """

    status: Literal[
        "ok", "rejected", "skipped", "not_found", "unavailable"
    ]
    contract: SpineContract
    preset_key: str | None = None
    stage: str | None = None
    object_type: str | None = None
    template: str | None = None
    sections: list[SpineK0PresetSectionRead] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None


class SpinePullResult(BaseModel):
    """Единый ответ pull-роутов: без UUID и без внутренних идентификаторов.

    `status`: `ok` (есть новые факты), `duplicate` (всё уже принято),
    `rejected` (отказ до записи; тело отдаётся с 422).
    """

    status: Literal[
        "ok", "duplicate", "rejected", "partial", "not_ready"
    ]
    contract: SpineContract
    accepted: int = 0
    duplicates: int = 0
    diagnostics: list[str] = Field(default_factory=list)
    payload_version: str | None = None
    fetched_at: datetime | None = None
    #: Только К3: применён ли **снимок покрытия** этим вызовом (`None` — у
    #: К4/К5 и у ответов без блока покрытия). `accepted` считает только факты
    #: комплектов (§5.8.1), поэтому `accepted=0` при `coverage_stored=true`
    #: читается как «комплекты не менялись, покрытие записано», а не
    #: «блок покрытия отвергнут» (дефект N2 прогона К3).
    coverage_stored: bool | None = None


class StageProgressRead(BaseModel):
    """Снимок факта К3/К4 (append-only) для чтения ГИПом.

    У строки-снимка **покрытия разделов** (К3, `external_id` = id этапа,
    §5.8) заполнены последние пять полей: `coverage_applied`, `section_scope`,
    `section_coverage`, `uncovered_sections`, `out_of_scope_waves`. У строк
    комплектов К3 и у снимка К4 они `None`/пустые — так потребитель отличает
    снимок покрытия от факта комплекта, не зная соглашения об `external_id`.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    release_stage_id: UUID
    contract: SpineContract
    external_id: str
    increment_status: IncrementStatus | None = None
    status_changed_at: datetime | None = None
    norm_hours_accepted: Decimal | None = None
    norm_hours_total: Decimal | None = None
    burnup: list[dict[str, Any]] = Field(default_factory=list)
    increments: list[dict[str, Any]] = Field(default_factory=list)
    backlog_item_external_ids: list[str] = Field(default_factory=list)
    forecast_acceptance_date: date | None = None
    forecast_generated_at: datetime | None = None
    plan_deviation_norm_hours: Decimal | None = None
    plan_deviation_days: int | None = None
    coverage_applied: bool | None = None
    section_scope: list[str] | None = None
    section_coverage: list[dict[str, Any]] | None = None
    uncovered_sections: list[str] = Field(default_factory=list)
    out_of_scope_waves: int | None = None
    #: Полнота снимка К4: `complete`/`partial`/`empty`/`not_implemented`.
    #: `None` — ответ признаков неполноты не содержал (строки К3).
    data_state: str | None = None
    #: Что СОД сказал о своих данных: `reason`, `not_implemented`,
    #: `approximation`, `basis`, `missing`. Пусто — оговорок не было.
    completeness: dict[str, Any] | None = None
    #: Проекции конверта ред. 2.7 из принятого факта (`raw`): `summary`
    #: (К4 — сводка скорости с `approximation`/`basis`, К5 — счётчики этапа),
    #: `cycles[]` (К4) и имена неотдаваемых величин (§4.1/§4.2).
    summary: dict[str, Any] | None = None
    cycles: list[dict[str, Any]] = Field(default_factory=list)
    not_implemented_fields: list[str] = Field(default_factory=list)
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_version: str
    received_at: datetime | None = None


class PresentationDocumentStatusRead(BaseModel):
    """Статус отдельного документа предъявления (А/В/С).

    `status` — канонический код `A`/`B`/`C` либо `None`, если значение СОД не
    распознано: тогда человек видит `raw_status` как есть (`recognized=False`).
    """

    status: str | None = None
    raw_status: str = ""
    external_id: str | None = None
    title: str | None = None
    field: str | None = None
    recognized: bool = False


class PresentationSetStatusRead(BaseModel):
    """Состояние комплекта/тома **как его прислал СОД** (без пересчёта).

    `state` — `A`/`B`/`C` (финальные) либо `under_review`/`annulled`
    (промежуточные); `None` — значение не распознано, смотри `raw_state`.
    """

    state: str | None = None
    raw_state: str = ""
    field: str | None = None
    scope: str | None = None
    recognized: bool = False


class PresentationOutcomeRead(BaseModel):
    """Протокол предъявления К5 для чтения (замечания — как есть)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    release_stage_id: UUID
    external_id: str
    increment_external_id: str | None = None
    outcome: PresentationOutcomeStatus
    presented_at: datetime | None = None
    remarks: list[dict[str, Any]] = Field(default_factory=list)
    backlog_item_external_ids: list[str] = Field(default_factory=list)
    source: ExternalIdSource = ExternalIdSource.SOD
    payload_version: str
    received_at: datetime | None = None
    decision: DecisionRead | None = None
    created_tasks: int = 0
    #: Статусы документов А/В/С и состояние комплекта/тома из строки протокола.
    #: Пустой перечень — СОД статусов не прислал (не «согласовано»).
    document_statuses: list[PresentationDocumentStatusRead] = Field(
        default_factory=list
    )
    set_status: PresentationSetStatusRead | None = None


class BacklogItemRfiLinkRead(BaseModel):
    """SLA-зависимость «элемент состава ↔ RFI» для чтения."""

    id: UUID
    backlog_item_id: UUID
    rfi_task_id: UUID
    sla_type: str
    affects_forecast: bool
    impact_days: int | None = None
    rfi_due_date: date | None = None
    rfi_state: RfiState | None = None
    is_overdue: bool = False


class BacklogItemRfiLinkCreate(BaseModel):
    """Тело запроса привязки RFI к элементу состава (действие ГИПа)."""

    rfi_task_id: UUID
    sla_type: str = Field(default="response", pattern="^(response|delivery|escalation)$")
    affects_forecast: bool = True
    impact_days: int | None = Field(default=None, ge=0, le=365)


class SpineHealthRead(BaseModel):
    """Health-панель спайна: очередь по статусам + последние вызовы."""

    outbox: dict[str, int] = Field(default_factory=dict)
    last_calls: list[SpineCallLogRead] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class SpinePullRejected(BaseModel):
    """Тело отказа pull (422): статус, контракт, диагностика; без UUID."""

    status: Literal["rejected"] = "rejected"
    contract: SpineContract
    diagnostics: list[str] = Field(default_factory=list)
