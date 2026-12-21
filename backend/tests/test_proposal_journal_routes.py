"""Роут-тесты G-B05/G-B06: предложения эскалации, отклонения, журнал.

httpx.AsyncClient + ASGITransport, отдельное FastAPI-приложение на тест,
живые гварды `enforce_ownership` + `require_permission` (подменяются только
актор, сессия и репозитории, которые читает гвард).
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_db_session,
    get_decision_journal_repo,
    get_decision_proposal_service,
    get_goal_proposal_service,
    get_management_decision_repo,
    get_rfi_agent_service,
    get_rfi_proposal_service,
)
from backend.src.adapters.api.routes.agent_proposals import (
    router as agent_proposals_router,
)
from backend.src.adapters.api.routes.decision_journal import (
    router as decision_journal_router,
)
from backend.src.adapters.api.routes.decisions import router as decisions_router
from backend.src.adapters.api.routes.goals import router as goals_router
from backend.src.adapters.api.routes.release_stages import (
    router as release_stages_router,
)
from backend.src.adapters.api.routes.rfis import router as rfis_router
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.decision_journal import (
    ACTION_REJECT_PROPOSAL,
    ENTITY_GOAL_PROPOSAL,
    ENTITY_MANAGEMENT_DECISION,
    DecisionJournalEntry,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    RfiState,
    UserRole,
)
from backend.tests.auth_test_utils import (
    empty_session,
    member_repo_stub,
    project_repo_stub,
)
from backend.tests.test_rfi_agent_service import (
    Env as AgentEnv,
)
from backend.tests.test_rfi_agent_service import (
    make_rfi,
)


def _make_task(project_id, state=RfiState.ESCALATED):
    return Task(
        id=uuid4(),
        project_id=project_id,
        title="RFI",
        is_rfi=True,
        rfi_state=state,
        rfi_due_date=date(2026, 12, 1),
        rfi_cause_decision_id=uuid4(),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _journal_entry(
    project_id,
    *,
    action=ACTION_REJECT_PROPOSAL,
    entity_type=ENTITY_GOAL_PROPOSAL,
    proposal_id=None,
    actor=None,
    reason="не актуально",
    entity_id=None,
    details=None,
    from_status=None,
    to_status=None,
):
    return DecisionJournalEntry(
        project_id=project_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id or proposal_id,
        proposal_id=proposal_id,
        actor_user_id=actor.id if actor is not None else None,
        actor_role=actor.role.value if actor is not None else None,
        reason=reason,
        from_status=from_status,
        to_status=to_status,
        details=details,
        created_at=datetime.now(UTC),
    )


class Harness:
    """Приложение со всеми затронутыми роутерами и живыми гвардами."""

    def __init__(self, *, actor: User, scope=object()) -> None:
        self.actor = actor
        self.scope = scope
        self.journal_repo = AsyncMock()
        self.journal_repo.list_recent = AsyncMock(return_value=[])
        self.journal_repo.list_transitions = AsyncMock(return_value=[])
        self.goal_proposal_service = AsyncMock()
        self.decision_proposal_service = AsyncMock()
        self.rfi_proposal_service = AsyncMock()
        self.agent_service = AsyncMock()
        self.goal_service = AsyncMock()
        self.decision_service = AsyncMock()
        self.rfi_service = AsyncMock()
        self.management_repo = AsyncMock()
        self._management_decision = None
        self.app = self._build()

    def _build(self) -> FastAPI:
        app = FastAPI()
        for router in (
            goals_router,
            decisions_router,
            rfis_router,
            agent_proposals_router,
            decision_journal_router,
            release_stages_router,
        ):
            app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.actor
        app.dependency_overrides[get_db_session] = empty_session
        app.dependency_overrides[deps.get_project_repo] = project_repo_stub
        app.dependency_overrides[deps.get_project_member_repo] = lambda: (
            member_repo_stub(self.scope)
        )
        app.dependency_overrides[get_decision_journal_repo] = (
            lambda: self.journal_repo
        )
        app.dependency_overrides[get_goal_proposal_service] = (
            lambda: self.goal_proposal_service
        )
        app.dependency_overrides[get_decision_proposal_service] = (
            lambda: self.decision_proposal_service
        )
        app.dependency_overrides[get_rfi_proposal_service] = (
            lambda: self.rfi_proposal_service
        )
        app.dependency_overrides[get_rfi_agent_service] = (
            lambda: self.agent_service
        )
        app.dependency_overrides[deps.get_goal_service] = (
            lambda: self.goal_service
        )
        app.dependency_overrides[deps.get_decision_service] = (
            lambda: self.decision_service
        )
        app.dependency_overrides[deps.get_rfi_service] = (
            lambda: self.rfi_service
        )
        app.dependency_overrides[get_management_decision_repo] = (
            lambda: self.management_repo
        )

        async def _get_decision(decision_id):
            return self._management_decision

        self.management_repo.get = AsyncMock(side_effect=_get_decision)
        return app

    async def request(self, method: str, url: str, body=None):
        async with AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        ) as client:
            return await client.request(method, url, json=body)


def gip() -> User:
    return User(id=uuid4(), name="ГИП", email="gip@example.com", role=UserRole.GIP)


def admin() -> User:
    return User(id=uuid4(), name="ADMIN", email="a@example.com", role=UserRole.ADMIN)


def observer() -> User:
    return User(id=uuid4(), name="Наблюдатель", role=UserRole.OBSERVER)


def lead() -> User:
    return User(id=uuid4(), name="Рук. группы", role=UserRole.GROUP_LEAD)


# ---------- G-B05: агент RFI, проектные роуты ----------


def _agent_harness(actor: User, scope, rfis):
    """Живой RfiAgentService (in-memory фейки) + живой гвард."""
    env = AgentEnv(rfis)
    h = Harness(actor=actor, scope=scope)
    h.app.dependency_overrides[get_rfi_agent_service] = lambda: env.service
    return h, env


@pytest.mark.asyncio
async def test_project_run_returns_preview_without_mutation():
    project_id = uuid4()
    actor = gip()
    rfi = make_rfi(project_id=project_id, state=RfiState.OPEN)
    h, env = _agent_harness(actor, project_id, [rfi])

    response = await h.request(
        "POST", f"/api/projects/{project_id}/agents/rfi/run"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "proposed"
    assert body["proposal_id"] is not None
    assert body["checked"] == 1
    assert body["items"][0]["rfi_id"] == str(rfi.id)
    assert "Просрочка" in body["items"][0]["basis"]
    assert "escalated" in body["items"][0]["consequence"]
    assert body["escalated"] == []
    # без подтверждения состояние RFI не изменилось
    assert rfi.rfi_state is RfiState.OPEN
    assert env.rfi_service.escalate_calls == []


@pytest.mark.asyncio
async def test_project_run_empty_status():
    project_id = uuid4()
    h, _env = _agent_harness(gip(), project_id, [])

    response = await h.request(
        "POST", f"/api/projects/{project_id}/agents/rfi/run"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "empty"
    assert body["proposal_id"] is None
    assert body["items"] == []


@pytest.mark.asyncio
async def test_project_run_foreign_project_404():
    actor = gip()
    own, foreign = uuid4(), uuid4()
    rfi = make_rfi(project_id=foreign, state=RfiState.OPEN)
    h, _env = _agent_harness(actor, own, [rfi])

    response = await h.request(
        "POST", f"/api/projects/{foreign}/agents/rfi/run"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL
    assert rfi.rfi_state is RfiState.OPEN


@pytest.mark.asyncio
async def test_project_run_observer_forbidden():
    project_id = uuid4()
    h, _env = _agent_harness(observer(), project_id, [])

    response = await h.request(
        "POST", f"/api/projects/{project_id}/agents/rfi/run"
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_confirm_route_applies_and_reject_route_does_not():
    project_id = uuid4()
    actor = gip()
    first = make_rfi(project_id=project_id, state=RfiState.OPEN)
    second = make_rfi(project_id=project_id, state=RfiState.SENT)
    h, env = _agent_harness(actor, project_id, [first, second])
    run = await env.service.run(project_id)
    await env.service.run(project_id)  # переиспользование открытого предложения

    confirmed = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
        {"proposal_id": str(run.proposal_id), "reason": "подтверждаю"},
    )

    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["decided_by"] == str(actor.id)
    assert body["reason"] == "подтверждаю"
    assert body["outcome"]["escalated_count"] == 2
    assert first.rfi_state is RfiState.ESCALATED
    assert second.rfi_state is RfiState.ESCALATED

    # повторное подтверждение идемпотентно
    again = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
        {"proposal_id": str(run.proposal_id)},
    )
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "confirmed"
    assert env.rfi_service.escalate_calls == [first.id, second.id]

    # отклонение уже подтверждённого — конфликт
    conflict = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/reject",
        {"proposal_id": str(run.proposal_id)},
    )
    assert conflict.status_code == 409


@pytest.mark.asyncio
async def test_reject_route_keeps_rfi_unchanged():
    project_id = uuid4()
    actor = gip()
    rfi = make_rfi(project_id=project_id, state=RfiState.OPEN)
    h, env = _agent_harness(actor, project_id, [rfi])
    run = await env.service.run(project_id)

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/reject",
        {"proposal_id": str(run.proposal_id), "reason": "ждём"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "rejected"
    assert body["reason"] == "ждём"
    assert rfi.rfi_state is RfiState.OPEN
    assert env.rfi_service.escalate_calls == []

    # повтор идемпотентен
    again = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/reject",
        {"proposal_id": str(run.proposal_id)},
    )
    assert again.status_code == 200
    assert again.json()["status"] == "rejected"


@pytest.mark.asyncio
async def test_confirm_route_requires_gip_or_admin():
    project_id = uuid4()
    rfi = make_rfi(project_id=project_id, state=RfiState.OPEN)
    actor = lead()
    h, env = _agent_harness(actor, project_id, [rfi])
    run = await env.service.run(project_id)

    for path in ("confirm", "reject"):
        response = await h.request(
            "POST",
            f"/api/projects/{project_id}/agents/rfi/proposals/{path}",
            {"proposal_id": str(run.proposal_id)},
        )
        assert response.status_code == 403, (path, response.text)
    assert rfi.rfi_state is RfiState.OPEN
    assert env.rfi_service.escalate_calls == []

    # ADMIN допущен
    h_admin, env_admin = _agent_harness(
        admin(), project_id, [rfi]
    )
    run_admin = await env_admin.service.run(project_id)
    ok = await h_admin.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
        {"proposal_id": str(run_admin.proposal_id)},
    )
    assert ok.status_code == 200, ok.text
    assert rfi.rfi_state is RfiState.ESCALATED


@pytest.mark.asyncio
async def test_confirm_stale_route_returns_409():
    project_id = uuid4()
    rfi = make_rfi(project_id=project_id, state=RfiState.OPEN)
    h, env = _agent_harness(gip(), project_id, [rfi])
    run = await env.service.run(project_id)
    rfi.rfi_state = RfiState.CLOSED

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
        {"proposal_id": str(run.proposal_id)},
    )

    assert response.status_code == 409
    assert "устарело" in response.json()["detail"]
    assert env.rfi_service.escalate_calls == []


@pytest.mark.asyncio
async def test_confirm_unknown_proposal_404():
    project_id = uuid4()
    h, _env = _agent_harness(gip(), project_id, [])

    response = await h.request(
        "POST",
        f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
        {"proposal_id": str(uuid4())},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_confirm_foreign_proposal_404():
    own, foreign = uuid4(), uuid4()
    rfi = make_rfi(project_id=foreign, state=RfiState.OPEN)
    h, env = _agent_harness(gip(), own, [rfi])
    run = await env.service.run(foreign)

    response = await h.request(
        "POST",
        f"/api/projects/{own}/agents/rfi/proposals/confirm",
        {"proposal_id": str(run.proposal_id)},
    )

    assert response.status_code == 404
    assert env.rfi_service.escalate_calls == []


@pytest.mark.asyncio
async def test_list_proposals_route_with_status_filter():
    project_id = uuid4()
    rfi = make_rfi(project_id=project_id, state=RfiState.OPEN)
    h, env = _agent_harness(gip(), project_id, [rfi])
    run = await env.service.run(project_id)
    await env.service.reject(project_id, run.proposal_id, user=gip())

    proposed = await h.request(
        "GET",
        f"/api/projects/{project_id}/agents/rfi/proposals?status=proposed",
    )
    rejected = await h.request(
        "GET",
        f"/api/projects/{project_id}/agents/rfi/proposals?status=rejected",
    )

    assert proposed.status_code == 200
    assert proposed.json() == []
    assert rejected.status_code == 200
    body = rejected.json()
    assert len(body) == 1
    assert body[0]["id"] == str(run.proposal_id)
    assert body[0]["status"] == "rejected"
    assert body[0]["items"][0]["rfi_id"] == str(rfi.id)
    assert "basis" in body[0]["items"][0]

    bad = await h.request(
        "GET",
        f"/api/projects/{project_id}/agents/rfi/proposals?status=bogus",
    )
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_agent_proposal_routes_require_token():
    project_id = uuid4()
    app = FastAPI()
    app.include_router(agent_proposals_router)
    app.dependency_overrides[get_db_session] = empty_session
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        requests = [
            ("POST", f"/api/projects/{project_id}/agents/rfi/run", None),
            ("GET", f"/api/projects/{project_id}/agents/rfi/proposals", None),
            (
                "POST",
                f"/api/projects/{project_id}/agents/rfi/proposals/confirm",
                {"proposal_id": str(uuid4())},
            ),
            (
                "POST",
                f"/api/projects/{project_id}/agents/rfi/proposals/reject",
                {"proposal_id": str(uuid4())},
            ),
        ]
        for method, url, payload in requests:
            response = await client.request(method, url, json=payload)
            assert response.status_code == 401, (method, url, response.text)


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
