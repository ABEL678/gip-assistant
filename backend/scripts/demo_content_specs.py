"""Спецификации демо-содержимого ЖК «Солнечный» (dataclass-описания).

Чистые описания без обращения к БД. Разделены по модулям:
`demo_content_data` — вводные, цели, задачи, действия;
`demo_content_refs` — нормы, результаты, решения, RFI, документы, сущности,
стандарты; `build_content(today)` собирает всё в `DemoContent`.

Естественные ключи (по ним сид ищет существующее и не создаёт дублей):
вводная — `name`, цель — `formulation`, задача — `title`, действие —
`formulation`, норма — `code`, результат — `formulation`, решение —
`formulation`, RFI — `title`, документ — `cipher`, тип сущности — `name`,
экземпляр сущности — `data["title"]`, стандарт — `(premise, type)`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from backend.src.domain.value_objects.document import (
    DocPartType,
    DocumentKind,
    DocumentLinkType,
    LifecycleStatus,
)
from backend.src.domain.value_objects.enums import (
    ActionState,
    DecisionLinkType,
    DecisionState,
    GoalState,
    NormType,
    PremiseCategory,
    ProjectStandardType,
    RfiState,
    TaskStatus,
)

#: Коды разделов проекта DEMO-2026 (пресет ПД, 13 верхних уровней).
PROJECT_SECTION_CODES: tuple[str, ...] = (
    "АР",
    "КР",
    "ИОС",
    "ПЗ",
    "ПЗУ",
    "ПОС",
    "ПБ",
    "ООС",
    "ОДИ",
    "ТХ",
    "СМ",
    "ТБЭ",
    "ИД",
)

DEFAULT_PROJECT_CODE = "DEMO-2026"
DEFAULT_OWNER_EMAIL = "owner@gip-demo.ru"


def _field(value: str, owner: str, source: str) -> dict[str, str]:
    """Поле данных вводной в формате `{value, owner, source}`."""
    return {"value": value, "owner": owner, "source": source}


@dataclass(frozen=True)
class PremiseSpec:
    name: str
    category: PremiseCategory
    source: str
    date: date
    data: dict[str, dict[str, str]]
    actual: bool = True
    mandatory: bool = True
    valid_until: date | None = None


@dataclass(frozen=True)
class GoalSpec:
    formulation: str
    deadline: date
    priority: int
    state: GoalState
    premise_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class TaskSpec:
    title: str
    description: str
    section_code: str
    status: TaskStatus
    deadline: date
    to_section_code: str | None = None
    sort_order: int = 0


@dataclass(frozen=True)
class ActionSpec:
    formulation: str
    task_title: str
    measurable_result: str
    deadline: date
    state: ActionState


@dataclass(frozen=True)
class NormSpec:
    code: str
    title: str
    norm_type: NormType


@dataclass(frozen=True)
class ResultSpec:
    formulation: str
    source: str


@dataclass(frozen=True)
class DecisionSpec:
    formulation: str
    rationale: str
    context: str
    deadline: date
    state: DecisionState
    premise_names: tuple[str, ...] = ()
    goal_formulations: tuple[str, ...] = ()


@dataclass(frozen=True)
class RfiSpec:
    title: str
    description: str
    rfi_state: RfiState
    rfi_due_date: date
    deadline: date
    section_code: str
    cause_decision: str | None = None
    cause_goal: str | None = None
    is_complex: bool = False


@dataclass(frozen=True)
class VersionSpec:
    version: str
    file_name: str
    text: str


@dataclass(frozen=True)
class DocumentSpec:
    document_type_code: str
    document_name: str
    cipher: str
    section_code: str
    document_kind: DocumentKind
    doc_part_type: DocPartType
    lifecycle_status: LifecycleStatus
    versions: tuple[VersionSpec, ...] = ()


@dataclass(frozen=True)
class DocumentLinkSpec:
    source_cipher: str
    target_cipher: str
    link_type: DocumentLinkType


@dataclass(frozen=True)
class DecisionLinkSpec:
    from_formulation: str
    to_formulation: str
    link_type: DecisionLinkType


@dataclass(frozen=True)
class DecisionNormSpec:
    decision_formulation: str
    norm_code: str


@dataclass(frozen=True)
class EntityRecordSpec:
    title: str
    data: dict[str, Any]


@dataclass(frozen=True)
class EntityTypeSpec:
    name: str
    icon: str
    color: str
    description: str
    fields: tuple[dict[str, Any], ...]
    records: tuple[EntityRecordSpec, ...]


@dataclass(frozen=True)
class ProjectStandardSpec:
    premise_name: str
    standard_type: ProjectStandardType
    value: dict[str, Any]


@dataclass(frozen=True)
class DemoContent:
    """Полный набор демо-содержимого проекта (в порядке заполнения)."""

    premises: tuple[PremiseSpec, ...]
    goals: tuple[GoalSpec, ...]
    tasks: tuple[TaskSpec, ...]
    actions: tuple[ActionSpec, ...]
    norms: tuple[NormSpec, ...]
    results: tuple[ResultSpec, ...]
    decisions: tuple[DecisionSpec, ...]
    decision_links: tuple[DecisionLinkSpec, ...]
    decision_norms: tuple[DecisionNormSpec, ...]
    rfis: tuple[RfiSpec, ...]
    documents: tuple[DocumentSpec, ...]
    document_links: tuple[DocumentLinkSpec, ...]
    entity_types: tuple[EntityTypeSpec, ...]
    standards: tuple[ProjectStandardSpec, ...]
