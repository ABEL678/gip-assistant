"""Роут-тесты G-B06: отклонение предложений, журнал, история, след утверждения.

Вынесено из `test_proposal_journal_routes.py` (лимит 800 строк на новый файл).
Общие хелперы (Harness с живыми гвардами, фабрики) импортируются оттуда.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.decision_journal import (
    ENTITY_GOAL_PROPOSAL,
    ENTITY_MANAGEMENT_DECISION,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    RfiState,
)
from backend.tests.test_proposal_journal_routes import (
    Harness,
    _journal_entry,
    _make_task,
    gip,
    observer,
)

# ---------- G-B06: отклонение предложений целей/решений/RFI ----------


@pytest.mark.asyncio
async def test_reject_goal_proposal_route_returns_journal_entry():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    entry = _journal_entry(
        project_id,
        entity_type=ENTITY_GOAL_PROPOSAL,
        proposal_id=proposal_id,
        actor=actor,
        reason="не актуально",
        details={"rule": "договор_срок"},
    )
    h.goal_proposal_service.reject_proposal = AsyncMock(return_value=entry)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/proposals/reject",
        {"proposal_id": str(proposal_id), "reason": "  не актуально "},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "reject_proposal"
    assert body["entity_type"] == "goal_proposal"
    assert body["proposal_id"] == str(proposal_id)
    assert body["actor_user_id"] == str(actor.id)
    assert body["actor_role"] == actor.role.value
    assert body["reason"] == "не актуально"
    kwargs = h.goal_proposal_service.reject_proposal.call_args.kwargs
    assert kwargs["actor_user_id"] == actor.id
    assert kwargs["actor_role"] == actor.role.value
    assert kwargs["reason"] == "  не актуально "


@pytest.mark.asyncio
async def test_reject_decision_proposal_route_returns_journal_entry():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    entry = _journal_entry(
        project_id,
        entity_type="decision_proposal",
        proposal_id=proposal_id,
        actor=actor,
        reason=None,
    )
    h.decision_proposal_service.reject_proposal = AsyncMock(
        return_value=entry
    )

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/decisions/proposals/reject",
        {"proposal_id": str(proposal_id)},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["entity_type"] == "decision_proposal"
    assert body["proposal_id"] == str(proposal_id)
    assert body["reason"] is None


@pytest.mark.asyncio
async def test_reject_rfi_proposal_route_returns_journal_entry():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    entry = _journal_entry(
        project_id,
        entity_type="rfi_proposal",
        proposal_id=proposal_id,
        actor=actor,
        reason="дубль",
    )
    h.rfi_proposal_service.reject_proposal = AsyncMock(return_value=entry)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/rfis/proposals/reject",
        {"proposal_id": str(proposal_id), "reason": "дубль"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["entity_type"] == "rfi_proposal"
    assert body["action"] == "reject_proposal"
    assert body["proposal_id"] == str(proposal_id)


@pytest.mark.asyncio
async def test_reject_proposal_unknown_returns_404():
    project_id = uuid4()
    h = Harness(actor=gip(), scope=project_id)
    h.goal_proposal_service.reject_proposal = AsyncMock(
        side_effect=ProposalNotFoundError("нет такого предложения")
    )

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/proposals/reject",
        {"proposal_id": str(uuid4())},
    )

    assert response.status_code == 404
    assert "нет такого предложения" in response.json()["detail"]


@pytest.mark.asyncio
async def test_reject_proposal_foreign_project_404():
    actor = gip()
    own, foreign = uuid4(), uuid4()
    h = Harness(actor=actor, scope=own)

    response = await h.request(
        "POST",
        f"/api/projects/{foreign}/decisions/proposals/reject",
        {"proposal_id": str(uuid4())},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL
    h.decision_proposal_service.reject_proposal.assert_not_awaited()


@pytest.mark.asyncio
async def test_reject_proposal_observer_forbidden():
    project_id = uuid4()
    h = Harness(actor=observer(), scope=project_id)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/rfis/proposals/reject",
        {"proposal_id": str(uuid4())},
    )

    assert response.status_code == 403
    h.rfi_proposal_service.reject_proposal.assert_not_awaited()


@pytest.mark.asyncio
async def test_reject_proposal_requires_proposal_id():
    project_id = uuid4()
    h = Harness(actor=gip(), scope=project_id)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/proposals/reject",
        {"reason": "без id"},
    )

    assert response.status_code == 422


# ---------- G-B06: журнал и история переходов ----------


@pytest.mark.asyncio
async def test_decision_journal_route_passes_filters_and_returns_entries():
    project_id = uuid4()
    actor = gip()
    h = Harness(actor=actor, scope=project_id)
    entry = _journal_entry(
        project_id,
        action="approve_from_proposal",
        entity_type="goal",
        proposal_id=uuid4(),
        actor=actor,
        reason=None,
        details={"formulation": "Цель"},
    )
    h.journal_repo.list_recent = AsyncMock(return_value=[entry])
    proposal_id = entry.proposal_id
    entity_id = entry.entity_id

    response = await h.request(
        "GET",
        f"/api/projects/{project_id}/decision-journal"
        f"?entity_type=goal&entity_id={entity_id}&action=approve_from_proposal"
        f"&proposal_id={proposal_id}&limit=10",
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["action"] == "approve_from_proposal"
    assert body[0]["proposal_id"] == str(proposal_id)
    assert body[0]["details"] == {"formulation": "Цель"}
    h.journal_repo.list_recent.assert_awaited_once_with(
        project_id=project_id,
        entity_type="goal",
        entity_id=entity_id,
        action="approve_from_proposal",
        proposal_id=proposal_id,
        limit=10,
    )


@pytest.mark.asyncio
async def test_decision_journal_route_foreign_project_404():
    h = Harness(actor=gip(), scope=uuid4())
    response = await h.request(
        "GET", f"/api/projects/{uuid4()}/decision-journal"
    )
    assert response.status_code == 404
    h.journal_repo.list_recent.assert_not_awaited()


@pytest.mark.asyncio
async def test_management_decision_transitions_route():
    project_id = uuid4()
    decision_id = uuid4()
    actor = gip()
    h = Harness(actor=actor, scope=project_id)
    h._management_decision = ManagementDecision(
        id=decision_id,
        project_id=project_id,
        release_stage_id=uuid4(),
        formulation="Решение",
        basis=ManagementDecisionBasis.RULE,
    )
    h.journal_repo.list_transitions = AsyncMock(
        return_value=[
            _journal_entry(
                project_id,
                action="status_transition",
                entity_type=ENTITY_MANAGEMENT_DECISION,
                entity_id=decision_id,
                actor=actor,
                reason="основание",
                from_status="proposed",
                to_status="approved",
                details=None,
            )
        ]
    )

    response = await h.request(
        "GET", f"/api/management-decisions/{decision_id}/transitions"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["decision_id"] == str(decision_id)
    assert body[0]["from_status"] == "proposed"
    assert body[0]["to_status"] == "approved"
    assert body[0]["actor_user_id"] == str(actor.id)
    assert body[0]["reason"] == "основание"
    h.journal_repo.list_transitions.assert_awaited_once_with(
        entity_type=ENTITY_MANAGEMENT_DECISION, entity_id=decision_id
    )


@pytest.mark.asyncio
async def test_management_decision_transitions_foreign_404():
    h = Harness(actor=gip(), scope=uuid4())
    h._management_decision = ManagementDecision(
        id=uuid4(),
        project_id=uuid4(),
        release_stage_id=uuid4(),
        formulation="Решение",
        basis=ManagementDecisionBasis.RULE,
    )
    response = await h.request(
        "GET",
        f"/api/management-decisions/{h._management_decision.id}/transitions",
    )
    assert response.status_code == 404
    h.journal_repo.list_transitions.assert_not_awaited()


# ---------- G-B06: утверждение из предложения (след + журнал) ----------


@pytest.mark.asyncio
async def test_goal_from_proposal_passes_trace_and_records_journal():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    goal_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    goal = Goal(
        id=goal_id,
        project_id=project_id,
        formulation="Цель из предложения",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        source_proposal_id=proposal_id,
        proposal_approved_by=actor.id,
        proposal_approved_at=datetime.now(UTC),
    )
    h.goal_service.create = AsyncMock(return_value=goal)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/from-proposal",
        {"formulation": "Цель из предложения", "proposal_id": str(proposal_id)},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_proposal_id"] == str(proposal_id)
    assert body["proposal_approved_by"] == str(actor.id)
    assert body["proposal_approved_at"] is not None
    h.goal_service.ensure_proposal_approvable.assert_awaited_once_with(
        project_id, proposal_id
    )
    create_kwargs = h.goal_service.create.call_args.kwargs
    assert create_kwargs["source_proposal_id"] == proposal_id
    assert create_kwargs["proposal_approved_by"] == actor.id
    assert create_kwargs["proposal_approved_at"] is not None
    record_kwargs = h.goal_service.record_proposal_approval.call_args.kwargs
    assert record_kwargs["goal_id"] == goal_id
    assert record_kwargs["proposal_id"] == proposal_id
    assert record_kwargs["actor"] is actor


@pytest.mark.asyncio
async def test_goal_from_proposal_rejected_proposal_409():
    project_id = uuid4()
    h = Harness(actor=gip(), scope=project_id)
    h.goal_service.ensure_proposal_approvable = AsyncMock(
        side_effect=ProposalConflictError("Предложение цели отклонено")
    )

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/from-proposal",
        {"formulation": "Цель", "proposal_id": str(uuid4())},
    )

    assert response.status_code == 409
    h.goal_service.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_goal_from_proposal_legacy_without_proposal_id():
    project_id = uuid4()
    actor = gip()
    goal_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    h.goal_service.create = AsyncMock(
        return_value=Goal(
            id=goal_id,
            project_id=project_id,
            formulation="Цель вручную",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
    )

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/goals/from-proposal",
        {"formulation": "Цель вручную"},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_proposal_id"] is None
    assert body["proposal_approved_by"] is None
    kwargs = h.goal_service.create.call_args.kwargs
    assert kwargs["source_proposal_id"] is None
    assert kwargs["proposal_approved_by"] is None
    assert kwargs["proposal_approved_at"] is None
    h.goal_service.ensure_proposal_approvable.assert_awaited_once_with(
        project_id, None
    )


@pytest.mark.asyncio
async def test_decision_from_proposal_passes_trace_and_records_journal():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    decision_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    decision = Decision(
        id=decision_id,
        project_id=project_id,
        formulation="Решение из предложения",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        source_proposal_id=proposal_id,
        proposal_approved_by=actor.id,
        proposal_approved_at=datetime.now(UTC),
    )
    h.decision_service.create = AsyncMock(return_value=decision)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/decisions/from-proposal",
        {
            "formulation": "Решение из предложения",
            "proposal_id": str(proposal_id),
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_proposal_id"] == str(proposal_id)
    assert body["proposal_approved_by"] == str(actor.id)
    create_kwargs = h.decision_service.create.call_args.kwargs
    assert create_kwargs["source_proposal_id"] == proposal_id
    assert create_kwargs["proposal_approved_by"] == actor.id
    record_kwargs = h.decision_service.record_proposal_approval.call_args.kwargs
    assert record_kwargs["decision_id"] == decision_id
    assert record_kwargs["proposal_id"] == proposal_id


@pytest.mark.asyncio
async def test_rfi_from_proposal_passes_trace_and_records_journal():
    project_id = uuid4()
    actor = gip()
    proposal_id = uuid4()
    rfi_id = uuid4()
    h = Harness(actor=actor, scope=project_id)
    rfi = _make_task(project_id, state=RfiState.OPEN)
    rfi.id = rfi_id
    rfi.source_proposal_id = proposal_id
    rfi.proposal_approved_by = actor.id
    rfi.proposal_approved_at = datetime.now(UTC)
    h.rfi_service.create = AsyncMock(return_value=rfi)
    h.rfi_proposal_service.ensure_proposal_approvable = AsyncMock()
    h.rfi_proposal_service.record_proposal_approval = AsyncMock()

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/rfis/from-proposal",
        {
            "formulation": "Запросить ИД",
            "rfi_cause_decision_id": str(uuid4()),
            "rfi_due_date": "2026-12-31",
            "proposal_id": str(proposal_id),
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_proposal_id"] == str(proposal_id)
    assert body["proposal_approved_by"] == str(actor.id)
    create_kwargs = h.rfi_service.create.call_args.kwargs
    assert create_kwargs["source_proposal_id"] == proposal_id
    assert create_kwargs["proposal_approved_by"] == actor.id
    assert create_kwargs["proposal_approved_at"] is not None
    h.rfi_proposal_service.ensure_proposal_approvable.assert_awaited_once_with(
        project_id, proposal_id
    )
    record_kwargs = (
        h.rfi_proposal_service.record_proposal_approval.call_args.kwargs
    )
    assert record_kwargs["rfi_id"] == rfi_id
    assert record_kwargs["proposal_id"] == proposal_id


@pytest.mark.asyncio
async def test_rfi_from_proposal_rejected_proposal_409():
    project_id = uuid4()
    h = Harness(actor=gip(), scope=project_id)
    h.rfi_proposal_service.ensure_proposal_approvable = AsyncMock(
        side_effect=ProposalConflictError("Предложение RFI отклонено")
    )

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/rfis/from-proposal",
        {
            "formulation": "Запросить ИД",
            "rfi_cause_decision_id": str(uuid4()),
            "rfi_due_date": "2026-12-31",
            "proposal_id": str(uuid4()),
        },
    )

    assert response.status_code == 409
    h.rfi_service.create.assert_not_awaited()
