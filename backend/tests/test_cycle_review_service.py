"""Тесты CycleReviewService — read-only «разбор цикла» (пакет 2, PDCA Check).

Проверяется, что «Check» собирается **из фактов**: последний снимок К4,
последний отчёт о покрытии разделов К3, агрегаты протоколов предъявления К5 и
список корректирующих действий этапа. Нет данных — пустые поля и `diagnostics`,
а не выдуманные значения (DOMAIN §4.4.1).
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from backend.src.domain.entities.corrective_action import CorrectiveAction
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.services.cycle_review_service import (
    CycleReviewNotFoundError,
    CycleReviewService,
)
from backend.src.domain.value_objects.enums import (
    CorrectiveActionState,
    PresentationOutcomeStatus,
    SpineContract,
    StageType,
)


class _StageRepo:
    def __init__(self, stages=()):
        self.stages = {item.id: item for item in stages}

    async def get(self, stage_id):
        return self.stages.get(stage_id)


class _ProgressRepo:
    def __init__(self, rows=()):
        self.rows = list(rows)

    async def list_by_stage(self, release_stage_id, *, contract=None):
        rows = [
            row
            for row in self.rows
            if row.release_stage_id == release_stage_id
            and (contract is None or row.contract == contract)
        ]
        return rows


class _OutcomeRepo:
    def __init__(self, outcomes=()):
        self.outcomes = list(outcomes)

    async def list_by_stage(self, release_stage_id):
        return [
            item
            for item in self.outcomes
            if item.release_stage_id == release_stage_id
        ]


class _ActionRepo:
    def __init__(self, actions=()):
        self.actions = list(actions)

    async def list_by_release_stage(self, release_stage_id):
        return [
            item
            for item in self.actions
            if item.release_stage_id == release_stage_id
        ]


def _stage(project_id):
    return ReleaseStage(project_id=project_id, name="Этап", stage=StageType.PD)


def _k4(stage_id, version, *, received_at, accepted="10", total="40",
        deviation_days=3, forecast=date(2027, 1, 10), burnup=None):
    return StageProgress(
        release_stage_id=stage_id,
        contract=SpineContract.K4,
        external_id="STAGE-1",
        payload_version=version,
        norm_hours_accepted=Decimal(accepted),
        norm_hours_total=Decimal(total),
        plan_deviation_norm_hours=Decimal("5.5"),
        plan_deviation_days=deviation_days,
        forecast_acceptance_date=forecast,
        forecast_generated_at=received_at,
        burnup=burnup if burnup is not None else [{"section_code": "КР", "accepted": 10, "total": 40}],
        data_state="complete",
        received_at=received_at,
    )


def _coverage(stage_id, version, *, received_at, uncovered=("ОВ",), waves=2):
    return StageProgress(
        release_stage_id=stage_id,
        contract=SpineContract.K3,
        external_id="STAGE-1",
        payload_version=version,
        coverage_applied=True,
        section_scope=["КР", "ОВ"],
        uncovered_sections=list(uncovered),
        out_of_scope_waves=waves,
        received_at=received_at,
    )


def _outcome(stage_id, external_id, outcome, remarks=()):
    return PresentationOutcome(
        release_stage_id=stage_id,
        external_id=external_id,
        outcome=outcome,
        payload_version="k5.test",
        remarks=list(remarks),
    )


def _service(*, stage, progress=(), outcomes=(), actions=()):
    return CycleReviewService(
        stage_repo=_StageRepo([stage]),
        progress_repo=_ProgressRepo(progress),
        outcome_repo=_OutcomeRepo(outcomes),
        action_repo=_ActionRepo(actions),
    )


@pytest.mark.asyncio
async def test_review_without_data_returns_blanks_and_diagnostics():
    stage = _stage(uuid4())
    service = _service(stage=stage)

    view = await service.review(stage.id)

    assert view.release_stage_id == stage.id
    assert view.project_id == stage.project_id
    assert view.k4 is None
    assert view.coverage is None
    assert view.outcomes.total == 0
    assert view.outcomes.accepted == 0
    assert view.outcomes.accepted_with_remarks == 0
    assert view.outcomes.rejected == 0
    assert view.outcomes.remarks_total == 0
    assert view.outcomes.remarks_by_severity == {}
    assert view.corrective_actions == []
    assert len(view.diagnostics) == 3
    assert any("К4" in text for text in view.diagnostics)
    assert any("покрыт" in text for text in view.diagnostics)
    assert any("К5" in text for text in view.diagnostics)


@pytest.mark.asyncio
async def test_review_uses_latest_k4_and_coverage_report():
    stage = _stage(uuid4())
    older = _k4(stage.id, "k4.old", received_at=datetime(2026, 12, 10, tzinfo=UTC))
    latest = _k4(
        stage.id,
        "k4.new",
        received_at=datetime(2026, 12, 17, tzinfo=UTC),
        accepted="25",
        deviation_days=7,
    )
    # Строка К3 комплекта (без отчёта о покрытии) в coverage не попадает.
    increment_row = StageProgress(
        release_stage_id=stage.id,
        contract=SpineContract.K3,
        external_id="INC-1",
        payload_version="k3.inc",
        received_at=datetime(2026, 12, 12, tzinfo=UTC),
    )
    coverage_older = _coverage(
        stage.id, "k3.cov.old", received_at=datetime(2026, 12, 11, tzinfo=UTC)
    )
    coverage_latest = _coverage(
        stage.id,
        "k3.cov.new",
        received_at=datetime(2026, 12, 16, tzinfo=UTC),
        uncovered=("КР", "ОВ"),
        waves=4,
    )
    service = _service(
        stage=stage,
        progress=[older, increment_row, coverage_older, latest, coverage_latest],
        outcomes=[
            _outcome(stage.id, "PR-1", PresentationOutcomeStatus.ACCEPTED)
        ],
    )

    view = await service.review(stage.id)

    assert view.k4 is not None
    assert view.k4.payload_version == "k4.new"
    assert view.k4.norm_hours_accepted == Decimal("25")
    assert view.k4.norm_hours_total == Decimal("40")
    assert view.k4.plan_deviation_norm_hours == Decimal("5.5")
    assert view.k4.plan_deviation_days == 7
    assert view.k4.forecast_acceptance_date == date(2027, 1, 10)
    assert view.k4.burnup[0]["section_code"] == "КР"
    assert view.k4.data_state == "complete"

    assert view.coverage is not None
    assert view.coverage.payload_version == "k3.cov.new"
    assert view.coverage.coverage_applied is True
    assert view.coverage.section_scope == ["КР", "ОВ"]
    assert view.coverage.uncovered_sections == ["КР", "ОВ"]
    assert view.coverage.out_of_scope_waves == 4

    assert view.diagnostics == []


@pytest.mark.asyncio
async def test_review_aggregates_outcomes_and_lists_actions():
    stage = _stage(uuid4())
    outcomes = [
        _outcome(
            stage.id,
            "PR-1",
            PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS,
            remarks=[
                {"external_id": "R-1", "severity": "Major"},
                {"external_id": "R-2", "severity": "minor"},
                {"external_id": "R-3"},
            ],
        ),
        _outcome(
            stage.id,
            "PR-2",
            PresentationOutcomeStatus.REJECTED,
            remarks=[{"external_id": "R-4", "severity": "blocking"}],
        ),
        _outcome(stage.id, "PR-3", PresentationOutcomeStatus.ACCEPTED),
    ]
    action = CorrectiveAction(
        project_id=stage.project_id,
        formulation="ввести контроль",
        release_stage_id=stage.id,
        state=CorrectiveActionState.PROPOSED,
    )
    foreign_action = CorrectiveAction(
        project_id=stage.project_id,
        formulation="чужой этап",
        release_stage_id=uuid4(),
    )
    service = _service(
        stage=stage, outcomes=outcomes, actions=[action, foreign_action]
    )

    view = await service.review(stage.id)

    assert view.outcomes.total == 3
    assert view.outcomes.accepted == 1
    assert view.outcomes.accepted_with_remarks == 1
    assert view.outcomes.rejected == 1
    assert view.outcomes.remarks_total == 4
    assert view.outcomes.remarks_by_severity == {
        "major": 1,
        "minor": 1,
        "unknown": 1,
        "blocking": 1,
    }
    assert [item.id for item in view.corrective_actions] == [action.id]


@pytest.mark.asyncio
async def test_review_unknown_stage_raises_not_found():
    stage = _stage(uuid4())
    service = _service(stage=stage)
    with pytest.raises(CycleReviewNotFoundError):
        await service.review(uuid4())
