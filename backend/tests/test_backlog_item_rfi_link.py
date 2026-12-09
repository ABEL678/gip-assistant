"""Тесты BacklogItemRfiLinkService (шаг 5.3, тесты 24–27)."""

from __future__ import annotations

from datetime import date

import pytest

from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.task import Task
from backend.src.domain.services.backlog_item_rfi_link_service import (
    BacklogItemRfiLinkService,
)
from backend.src.domain.value_objects.enums import RfiState
from backend.tests.spine_test_utils import (
    SodMock,
    make_pull_bundle,
    seed_backlog_item,
    seed_project,
    seed_stage,
)


async def _setup(bundle):
    project = await seed_project(bundle.session)
    stage = await seed_stage(
        bundle.session, project.id, spine_external_id="stage-ext-1"
    )
    item = await seed_backlog_item(bundle.session, project.id, stage.id)
    decision = await bundle.decision_repo.save(
        Decision(project_id=project.id, formulation="Решение-источник RFI")
    )
    return project, stage, item, decision


async def _rfi(bundle, project_id, decision_id, *, is_rfi: bool = True) -> Task:
    return await bundle.task_repo.save(
        Task(
            project_id=project_id,
            title="RFI: уточнить исходные данные",
            is_rfi=is_rfi,
            rfi_state=RfiState.OPEN if is_rfi else None,
            rfi_cause_decision_id=decision_id if is_rfi else None,
            rfi_due_date=date(2026, 5, 1) if is_rfi else None,
        )
    )


def _service(bundle) -> BacklogItemRfiLinkService:
    return BacklogItemRfiLinkService(
        link_repo=bundle.rfi_link_repo,
        backlog_repo=bundle.backlog_repo,
        task_repo=bundle.task_repo,
        progress_repo=bundle.progress_repo,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_create_link_ok(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project, stage, item, decision = await _setup(bundle)
    task = await _rfi(bundle, project.id, decision.id)

    link = await _service(bundle).create(
        item.id, task.id, sla_type="response", impact_days=5
    )

    assert link.backlog_item_id == item.id
    assert link.rfi_task_id == task.id
    assert link.sla_type == "response"
    assert link.impact_days == 5
    stored = await bundle.rfi_link_repo.list_by_stage(stage.id)
    assert [row.id for row in stored] == [link.id]


@pytest.mark.asyncio(loop_scope="function")
async def test_link_rejects_non_rfi_task(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project, stage, item, decision = await _setup(bundle)
    task = await _rfi(bundle, project.id, decision.id, is_rfi=False)

    with pytest.raises(ValueError, match="is_rfi"):
        await _service(bundle).create(item.id, task.id)


@pytest.mark.asyncio(loop_scope="function")
async def test_link_rejects_other_project(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project, stage, item, decision = await _setup(bundle)
    other_project = await seed_project(bundle.session)
    other_decision = await bundle.decision_repo.save(
        Decision(
            project_id=other_project.id, formulation="Решение другого проекта"
        )
    )
    foreign_task = await _rfi(
        bundle, other_project.id, other_decision.id
    )

    with pytest.raises(ValueError, match="разным проектам"):
        await _service(bundle).create(item.id, foreign_task.id)


@pytest.mark.asyncio(loop_scope="function")
async def test_link_duplicate_idempotent(spine_session):
    bundle = make_pull_bundle(spine_session, SodMock())
    project, stage, item, decision = await _setup(bundle)
    task = await _rfi(bundle, project.id, decision.id)
    service = _service(bundle)

    first = await service.create(item.id, task.id)
    second = await service.create(item.id, task.id)

    assert first.id == second.id
    assert len(await service.list_by_stage(stage.id)) == 1
