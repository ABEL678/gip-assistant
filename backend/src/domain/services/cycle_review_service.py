"""CycleReviewService — read-only «разбор цикла» (PDCA «Check», пакет 2).

«Check» — **только факты**: последний снимок К4 (нормо-часы, отклонение от
плана, прогноз приёмки, burn-up), последний отчёт о покрытии разделов К3
(`coverage_applied`, `section_scope`, `uncovered_sections`, `out_of_scope_waves`),
агрегаты протоколов предъявления К5 (исходы и замечания по severity) и
корректирующие действия этапа. Ничего не пишется.

Правило DOMAIN §4.4.1: нет данных — не выдумываем. Пустых снимков сервис не
создаёт: отсутствующие факты приходят как `None`/нули плюс `diagnostics`
(что именно не пришло от СОД).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.src.domain.entities.corrective_action import CorrectiveAction
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.ports.repositories import (
    CorrectiveActionRepository,
    PresentationOutcomeRepository,
    ReleaseStageRepository,
    StageProgressRepository,
)
from backend.src.domain.value_objects.enums import (
    PresentationOutcomeStatus,
    SpineContract,
)

#: Ключ замечания без severity в агрегате (`remarks_by_severity`).
UNKNOWN_SEVERITY = "unknown"


@dataclass(frozen=True)
class K4Facts:
    """Последний снимок К4 (факты этапа от СОД)."""

    payload_version: str
    received_at: datetime | None
    norm_hours_accepted: Decimal | None
    norm_hours_total: Decimal | None
    plan_deviation_norm_hours: Decimal | None
    plan_deviation_days: int | None
    forecast_acceptance_date: date | None
    forecast_generated_at: datetime | None
    burnup: list[dict[str, Any]] = field(default_factory=list)
    data_state: str | None = None


@dataclass(frozen=True)
class CoverageFacts:
    """Последний отчёт о покрытии разделов К3 (снимок этапа)."""

    payload_version: str
    received_at: datetime | None
    coverage_applied: bool
    section_scope: list[str] | None
    uncovered_sections: list[str] = field(default_factory=list)
    out_of_scope_waves: int | None = None


@dataclass(frozen=True)
class OutcomeFacts:
    """Агрегаты протоколов предъявления К5 (исходы и замечания)."""

    total: int = 0
    accepted: int = 0
    accepted_with_remarks: int = 0
    rejected: int = 0
    remarks_total: int = 0
    remarks_by_severity: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class CycleReviewView:
    """Разбор цикла этапа: факты Check + корректирующие действия Act."""

    release_stage_id: UUID
    project_id: UUID
    k4: K4Facts | None
    coverage: CoverageFacts | None
    outcomes: OutcomeFacts
    corrective_actions: list[CorrectiveAction]
    diagnostics: list[str]


class CycleReviewNotFoundError(LookupError):
    """Релиз-этап не найден (ответ API — 404)."""


class CycleReviewService:
    """Read-only «разбор цикла» по релиз-этапу."""

    def __init__(
        self,
        stage_repo: ReleaseStageRepository,
        progress_repo: StageProgressRepository,
        outcome_repo: PresentationOutcomeRepository,
        action_repo: CorrectiveActionRepository,
    ) -> None:
        self._stage_repo = stage_repo
        self._progress_repo = progress_repo
        self._outcome_repo = outcome_repo
        self._action_repo = action_repo

    async def review(self, release_stage_id: UUID) -> CycleReviewView:
        """Собрать факты цикла этапа (ничего не записывая).

        Raises:
            CycleReviewNotFoundError: этапа нет.
        """
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise CycleReviewNotFoundError(
                f"релиз-этап не найден: {release_stage_id}"
            )
        progress = await self._progress_repo.list_by_stage(release_stage_id)
        diagnostics: list[str] = []

        k4_rows = [row for row in progress if row.contract == SpineContract.K4]
        latest_k4 = k4_rows[-1] if k4_rows else None
        if latest_k4 is None:
            diagnostics.append("снимок К4 по этапу не принят: фактов К4 нет")

        coverage_rows = [
            row
            for row in progress
            if row.contract == SpineContract.K3
            and row.coverage_applied is not None
        ]
        coverage_row = coverage_rows[-1] if coverage_rows else None
        if coverage_row is None:
            diagnostics.append(
                "отчёт о покрытии разделов К3 по этапу не принят"
            )

        outcomes = await self._outcome_repo.list_by_stage(release_stage_id)
        if not outcomes:
            diagnostics.append("протоколов предъявления К5 по этапу нет")
        actions = await self._action_repo.list_by_release_stage(release_stage_id)

        return CycleReviewView(
            release_stage_id=stage.id,
            project_id=stage.project_id,
            k4=self._k4_facts(latest_k4),
            coverage=self._coverage_facts(coverage_row),
            outcomes=self._outcome_facts(outcomes),
            corrective_actions=list(actions),
            diagnostics=diagnostics,
        )

    @staticmethod
    def _k4_facts(row: StageProgress | None) -> K4Facts | None:
        if row is None:
            return None
        return K4Facts(
            payload_version=row.payload_version,
            received_at=row.received_at,
            norm_hours_accepted=row.norm_hours_accepted,
            norm_hours_total=row.norm_hours_total,
            plan_deviation_norm_hours=row.plan_deviation_norm_hours,
            plan_deviation_days=row.plan_deviation_days,
            forecast_acceptance_date=row.forecast_acceptance_date,
            forecast_generated_at=row.forecast_generated_at,
            burnup=list(row.burnup or []),
            data_state=row.data_state,
        )

    @staticmethod
    def _coverage_facts(row: StageProgress | None) -> CoverageFacts | None:
        if row is None:
            return None
        return CoverageFacts(
            payload_version=row.payload_version,
            received_at=row.received_at,
            coverage_applied=bool(row.coverage_applied),
            section_scope=(
                list(row.section_scope)
                if row.section_scope is not None
                else None
            ),
            uncovered_sections=list(row.uncovered_sections or []),
            out_of_scope_waves=row.out_of_scope_waves,
        )

    @staticmethod
    def _outcome_facts(outcomes) -> OutcomeFacts:
        counts = {status: 0 for status in PresentationOutcomeStatus}
        remarks_total = 0
        by_severity: dict[str, int] = {}
        for outcome in outcomes:
            counts[outcome.outcome] = counts.get(outcome.outcome, 0) + 1
            for remark in outcome.remarks or []:
                if not isinstance(remark, dict):
                    continue
                remarks_total += 1
                severity = str(remark.get("severity") or "").strip().lower()
                key = severity or UNKNOWN_SEVERITY
                by_severity[key] = by_severity.get(key, 0) + 1
        return OutcomeFacts(
            total=len(outcomes),
            accepted=counts[PresentationOutcomeStatus.ACCEPTED],
            accepted_with_remarks=counts[
                PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS
            ],
            rejected=counts[PresentationOutcomeStatus.REJECTED],
            remarks_total=remarks_total,
            remarks_by_severity=by_severity,
        )
