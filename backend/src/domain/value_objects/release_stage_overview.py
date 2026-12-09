"""Доменные read-модели обзора релиз-этапа (шаг 5.3).

Чистый stdlib: агрегаты для страницы этапа — без fastapi/sqlalchemy/pydantic.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.backlog_item_rfi_link import BacklogItemRfiLink
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    PresentationOutcomeStatus,
)


@dataclass
class RfiLinkView:
    """SLA-зависимость RFI с реквизитами RFI-задачи."""

    link: BacklogItemRfiLink
    task: Task | None = None
    is_overdue: bool = False


@dataclass
class BacklogItemOverview:
    """Строка элемента состава работ в обзоре этапа."""

    item: BacklogItem
    external_id: str | None = None
    increment_external_id: str | None = None
    increment_status: IncrementStatus | None = None
    outcome: PresentationOutcomeStatus | None = None
    outcome_external_id: str | None = None
    remarks_count: int = 0
    rfi_links: list[RfiLinkView] = field(default_factory=list)
    overdue_rfi: bool = False


@dataclass
class ReleaseStageOverview:
    """Агрегат страницы этапа (без расчёта прогноза — только факт СОД)."""

    stage: ReleaseStage
    milestones: list[ReleaseStageMilestone] = field(default_factory=list)
    items: list[BacklogItemOverview] = field(default_factory=list)
    progress: list[StageProgress] = field(default_factory=list)
    latest_k4: StageProgress | None = None
    outcomes: list[PresentationOutcome] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)
    # К5: решение и число Task по протоколу — из реестра/всех версий, а не из
    # `remark_actions` конкретной строки (новая версия протокола их не хранит).
    presentation_decisions: dict[str, Decision] = field(default_factory=dict)
    presentation_task_counts: dict[str, int] = field(default_factory=dict)
    rfi_links: list[BacklogItemRfiLink] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
