"""Service-тесты pull К5 (замечания предъявления, шаг 5.3, тесты 16–23, 44)."""

from __future__ import annotations

import pytest

from backend.src.domain.value_objects.enums import (
    DecisionState,
    DecisionType,
    ExternalIdObjectType,
    PresentationOutcomeStatus,
    TaskStatus,
)
from backend.tests.spine_test_utils import (
    SodMock,
    k3_body,
    k5_body,
    make_pull_bundle,
    seed_project,
    seed_stage,
)


async def _setup(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    return project, stage


def _presentation(**overrides):
    base = {
        "external_id": "PR-1",
        "increment_external_id": "INC-1",
        "backlog_item_external_ids": ["BI-1"],
        "outcome": "accepted_with_remarks",
        "presented_at": "2026-05-05T10:00:00+00:00",
        "remarks": [
            {
                "external_id": "RM-1",
                "formulation": "Уточнить узел А",
                "severity": "blocking",
                "section_code": "АР",
                "due_date": "2026-05-20",
            }
        ],
    }
    base.update(overrides)
    return base


async def _tasks(bundle, project_id):
    return await bundle.task_repo.get_by_project(project_id)


async def _decisions(bundle, project_id):
    return await bundle.decision_repo.list_by_project(project_id)


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_creates_outcome_and_task(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code, "stage-ext-1", presentations=[_presentation()]
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "ok"
    assert result.accepted == 1
    outcomes = await bundle.outcome_repo.list_by_stage(stage.id)
    assert len(outcomes) == 1
    assert outcomes[0].outcome is PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS
    assert len(outcomes[0].remark_actions) == 1
    assert outcomes[0].remark_actions[0]["kind"] == "task"

    tasks = await _tasks(bundle, project.id)
    assert len(tasks) == 1
    assert tasks[0].title == "Уточнить узел А"
    assert tasks[0].status == TaskStatus.NOT_STARTED
    assert tasks[0].source == "spine_k5"
    assert tasks[0].section_code == "АР"
    assert tasks[0].deadline.isoformat() == "2026-05-20"


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_repeat_no_duplicate_task(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code, "stage-ext-1", presentations=[_presentation()]
    )

    await bundle.sync.pull_k5(stage.id)
    second = await bundle.sync.pull_k5(stage.id)

    assert second.status == "duplicate"
    assert second.duplicates == 1
    assert len(await _tasks(bundle, project.id)) == 1
    assert len(await bundle.outcome_repo.list_by_stage(stage.id)) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_new_version_same_remark_no_duplicate(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code, "stage-ext-1", presentations=[_presentation()]
    )
    await bundle.sync.pull_k5(stage.id)

    # Новая версия того же протокола: изменилась только дата предъявления.
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(presented_at="2026-05-06T10:00:00+00:00")
        ],
    )
    result = await bundle.sync.pull_k5(stage.id)

    assert result.accepted == 1
    assert result.duplicates == 0
    assert len(await bundle.outcome_repo.list_by_stage(stage.id)) == 2
    assert len(await _tasks(bundle, project.id)) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_rejected_creates_presentation_decision(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(
                outcome="rejected",
                remarks=[
                    {
                        "external_id": "RM-9",
                        "formulation": "Комплект не соответствует ТЗ",
                        "severity": "blocking",
                        "section_code": "АР",
                        "due_date": None,
                    }
                ],
            )
        ],
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "ok"
    decisions = await _decisions(bundle, project.id)
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision.decision_type is DecisionType.PRESENTATION
    assert decision.state is DecisionState.PROPOSED
    assert "PR-1" in decision.formulation

    links = await bundle.link_repo.list_by_object(
        ExternalIdObjectType.DECISION, decision.id
    )
    assert len(links) == 1
    assert links[0].external_id == "PR-1"
    assert links[0].is_active is True


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_minor_and_unknown_severity_not_materialized(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(
                remarks=[
                    {
                        "external_id": "RM-minor",
                        "formulation": "Оформить ссылку на норму",
                        "severity": "minor",
                        "section_code": "АР",
                        "due_date": None,
                    },
                    {
                        "external_id": "RM-unknown",
                        "formulation": "Проверить ведомость",
                        "severity": "cosmetic",
                        "section_code": "АР",
                        "due_date": None,
                    },
                ]
            )
        ],
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "ok"
    assert await _tasks(bundle, project.id) == []
    assert any("неизвестная severity" in d for d in result.diagnostics)
    outcomes = await bundle.outcome_repo.list_by_stage(stage.id)
    assert len(outcomes[0].remarks) == 2  # факты сохранены как есть


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_facts_are_not_edited(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    presentation = _presentation()
    sod.bodies["/presentations/"] = k5_body(
        project.code, "stage-ext-1", presentations=[presentation]
    )

    await bundle.sync.pull_k5(stage.id)

    outcome = (await bundle.outcome_repo.list_by_stage(stage.id))[0]
    assert outcome.remarks == presentation["remarks"]
    assert outcome.raw == presentation
    assert outcome.increment_external_id == "INC-1"


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_long_remark_skips_object_but_accepts_fact(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(
                remarks=[
                    {
                        "external_id": "RM-long",
                        "formulation": "Очень длинное замечание " * 30,
                        "severity": "major",
                        "section_code": "АР",
                        "due_date": None,
                    }
                ]
            )
        ],
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "ok"
    assert result.accepted == 1  # факт принят
    assert await _tasks(bundle, project.id) == []
    assert any("длиннее" in d for d in result.diagnostics)


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_backlog_refs_attributed_to_elements(spine_session):
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/increments/"] = k3_body(
        project.code,
        "stage-ext-1",
        increments=[
            {
                "external_id": "INC-1",
                "status": "accepted",
                "status_changed_at": "2026-05-01T10:00:00+00:00",
                "backlog_item_external_ids": ["BI-1", "BI-2"],
            }
        ],
    )
    await bundle.sync.pull_k3(stage.id)

    # В payload К5 привязки нет — выводится из принятого К3 по комплекту.
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(backlog_item_external_ids=[])
        ],
    )
    await bundle.sync.pull_k5(stage.id)

    outcome = (await bundle.outcome_repo.list_by_stage(stage.id))[0]
    assert outcome.backlog_item_external_ids == ["BI-1", "BI-2"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_two_protocols_same_increment(spine_session):
    """Два протокола одного комплекта → два решения, обе ссылки активны."""
    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(external_id="PR-1", outcome="rejected", remarks=[]),
            _presentation(
                external_id="PR-2",
                outcome="rejected",
                presented_at="2026-06-05T10:00:00+00:00",
                remarks=[],
            ),
        ],
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "ok"
    assert result.accepted == 2
    decisions = await _decisions(bundle, project.id)
    assert len(decisions) == 2
    active_external_ids = set()
    for decision in decisions:
        links = await bundle.link_repo.list_by_object(
            ExternalIdObjectType.DECISION, decision.id
        )
        assert [link.is_active for link in links] == [True]
        active_external_ids.add(links[0].external_id)
    assert active_external_ids == {"PR-1", "PR-2"}
    outcomes = await bundle.outcome_repo.list_by_stage(stage.id)
    assert {o.external_id for o in outcomes} == {"PR-1", "PR-2"}


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_reversion_keeps_decision_visible(spine_session):
    """v2 того же протокола: Decision/счётчик задач не теряются в read-модели."""
    from backend.src.domain.services.release_stage_view_service import (
        ReleaseStageViewService,
    )

    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[_presentation(outcome="rejected", remarks=[])],
    )
    await bundle.sync.pull_k5(stage.id)

    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[
            _presentation(
                outcome="rejected",
                presented_at="2026-06-05T10:00:00+00:00",
                remarks=[],
            )
        ],
    )
    second = await bundle.sync.pull_k5(stage.id)
    assert second.accepted == 1

    view = ReleaseStageViewService(
        stage_repo=bundle.stage_repo,
        milestone_repo=bundle.milestone_repo,
        backlog_repo=bundle.backlog_repo,
        progress_repo=bundle.progress_repo,
        outcome_repo=bundle.outcome_repo,
        decision_repo=bundle.decision_repo,
        rfi_link_repo=bundle.rfi_link_repo,
        link_repo=bundle.link_repo,
        task_repo=bundle.task_repo,
    )
    overview = await view.build_overview(stage.id)
    assert "PR-1" in overview.presentation_decisions
    assert overview.presentation_decisions["PR-1"].state is DecisionState.PROPOSED


@pytest.mark.asyncio(loop_scope="function")
async def test_k5_version_downgrade_rejected_without_partial(spine_session):
    """Откат версии К5 (хранимая v2, приходит v1) — 422 без записи фактов."""
    from datetime import UTC, datetime

    from backend.src.domain.entities.presentation_outcome import (
        PresentationOutcome,
    )

    sod = SodMock()
    bundle = make_pull_bundle(spine_session, sod)
    project, stage = await _setup(bundle)
    await bundle.outcome_repo.add_if_absent(
        PresentationOutcome(
            release_stage_id=stage.id,
            external_id="PR-1",
            outcome=PresentationOutcomeStatus.ACCEPTED,
            payload_version="k5-presentations-v2.old",
            presented_at=datetime(2026, 5, 1, tzinfo=UTC),
            received_at=datetime(2026, 5, 1, tzinfo=UTC),
        )
    )
    sod.bodies["/presentations/"] = k5_body(
        project.code,
        "stage-ext-1",
        presentations=[_presentation(external_id="PR-1", remarks=[])],
    )

    result = await bundle.sync.pull_k5(stage.id)

    assert result.status == "rejected"
    assert any("откат версии" in item for item in result.diagnostics)
    outcomes = await bundle.outcome_repo.list_by_stage(stage.id)
    assert len(outcomes) == 1
