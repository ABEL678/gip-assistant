"""HTTP-тесты G-B08: контур ManagementDecision (реальная тестовая БД).

Проверяют: HTTP-создание черновика (proposed), чтение/список/детали/история,
права (ГИП/ADMIN утверждают, участник/ИИ-роль не может переходов), полный
happy path proposed→approved→sent→implemented→verified, недопустимые
переходы, журнал (кто/когда/основание/результат), from-proposal только с
proposal_id, идемпотентность send, «нельзя принять реализацию без плана»,
изоляцию проекта (404).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.db.repositories.decision_journal_repository import (
    SqlAlchemyDecisionJournalRepository,
)
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.goal_repository import (
    SqlAlchemyGoalRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.domain.entities.decision_journal import (
    ACTION_REJECT_PROPOSAL,
    ENTITY_DECISION_PROPOSAL,
    DecisionJournalEntry,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.services.decision_proposal_service import (
    DecisionProposalService,
)
from backend.src.domain.services.spine_sync_service import K1_SCHEMA
from backend.src.domain.value_objects.enums import ManagementDecisionStatus
from backend.tests.decision_api_utils import (
    add_item,
    approve,
    create_decision,
    create_plan,
    decision_body,
    journal,
    make_env,
    ready_decision_with_plan,
    transitions,
)
from backend.tests.spine_test_utils import seed_project, seed_stage

_PATH = "/api/projects/{project_id}/management-decisions"
_DECISION = "/api/management-decisions/{decision_id}"


@pytest.mark.asyncio(loop_scope="function")
async def test_create_draft_via_http_is_proposed_and_journaled(spine_session):
    env = await make_env(spine_session)
    env.api.as_user(env.lead)
    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(env.stage.id, reason="  инициатива группы  "),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "proposed"
    assert body["project_id"] == str(env.project.id)
    assert body["release_stage_id"] == str(env.stage.id)
    assert body["created_by"] == str(env.lead.id)
    assert body["approved_by"] is None
    assert body["approved_at"] is None
    assert body["rationale"] == "Обоснование управленческого решения"
    assert body["basis_ref"] == "правило-1"

    rows = await transitions(env, body["id"])
    assert len(rows) == 1
    assert rows[0]["decision_id"] == body["id"]
    assert rows[0]["from_status"] is None
    assert rows[0]["to_status"] == "proposed"
    assert rows[0]["actor_user_id"] == str(env.lead.id)
    assert rows[0]["actor_role"] == "GROUP_LEAD"
    assert rows[0]["reason"] == "инициатива группы"
    assert rows[0]["proposal_id"] is None
    assert rows[0]["details"]["basis"] == "rule"
    assert rows[0]["details"]["basis_ref"] == "правило-1"
    assert rows[0]["details"]["rationale"] == (
        "Обоснование управленческого решения"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_read_list_details_transitions_available_to_any_member(
    spine_session,
):
    env = await make_env(spine_session)
    decision = await create_decision(env)
    env.api.as_user(env.observer)

    details = await env.api.request(
        "GET", _DECISION.format(decision_id=decision["id"])
    )
    assert details.status_code == 200
    assert details.json()["id"] == decision["id"]

    by_project = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id)
    )
    assert by_project.status_code == 200
    assert [row["id"] for row in by_project.json()] == [decision["id"]]

    by_stage = await env.api.request(
        "GET", "/api/management-decisions",
        params={"release_stage_id": str(env.stage.id)},
    )
    assert by_stage.status_code == 200
    assert [row["id"] for row in by_stage.json()] == [decision["id"]]

    by_status = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id),
        params={"status": "approved"},
    )
    assert by_status.status_code == 200
    assert by_status.json() == []

    rows = await env.api.request(
        "GET",
        f"/api/management-decisions/{decision['id']}/transitions",
    )
    assert rows.status_code == 200
    assert len(rows.json()) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_create_decision_observer_forbidden(spine_session):
    env = await make_env(spine_session)
    env.api.as_user(env.observer)

    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(env.stage.id),
    )
    assert response.status_code == 403


@pytest.mark.asyncio(loop_scope="function")
async def test_create_decision_foreign_project_404(spine_session):
    env = await make_env(spine_session)
    foreign = await seed_project(spine_session)
    env.api.as_user(env.lead)

    response = await env.api.request(
        "POST",
        _PATH.format(project_id=foreign.id),
        decision_body(env.stage.id),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_create_decision_with_stage_of_foreign_project_rejected(
    spine_session,
):
    env = await make_env(spine_session)
    other_project = await seed_project(spine_session)
    other_stage = await seed_stage(spine_session, other_project.id)
    env.api.as_user(env.lead)

    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(other_stage.id),
    )
    assert response.status_code == 400
    listed = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id)
    )
    assert listed.json() == []


@pytest.mark.asyncio(loop_scope="function")
async def test_only_gip_or_admin_approves(spine_session):
    env = await make_env(spine_session)
    decision = await create_decision(env)

    for actor in (env.lead, env.observer, env.org_head):
        env.api.as_user(actor)
        denied = await env.api.request(
            "POST",
            f"/api/management-decisions/{decision['id']}/approve",
            {"reason": "не мой уровень"},
        )
        assert denied.status_code == 403, (actor.role, denied.text)

    env.api.as_user(env.admin)
    approved = await env.api.request(
        "POST",
        f"/api/management-decisions/{decision['id']}/approve",
        {"reason": "утверждает администратор"},
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    assert body["approved_by"] == str(env.admin.id)
    assert body["approved_at"] is not None

    repeat = await env.api.request(
        "POST", f"/api/management-decisions/{decision['id']}/approve"
    )
    assert repeat.status_code == 400
    rows = await transitions(env, decision["id"])
    assert [(r["from_status"], r["to_status"]) for r in rows] == [
        (None, "proposed"),
        ("proposed", "approved"),
    ]
    assert rows[1]["actor_role"] == "ADMIN"
    assert rows[1]["reason"] == "утверждает администратор"
    assert rows[1]["details"] == {"result": "approved"}


@pytest.mark.asyncio(loop_scope="function")
async def test_happy_path_statuses_and_journal_trail(spine_session):
    env = await make_env(spine_session)
    decision, plan, item = await ready_decision_with_plan(env)
    assert decision["status"] == "proposed"
    assert plan["status"] == "ready"
    assert item["backlog_item_id"] == str(env.item.id)
    assert item["man_hours"] == "40.00"

    env.api.as_user(env.gip)
    sent = await env.api.request(
        "POST",
        f"/api/management-decisions/{decision['id']}/send",
        {"reason": "передать в СОД"},
    )
    assert sent.status_code == 200, sent.text
    sent_body = sent.json()
    assert sent_body["status"] == "ok"
    assert sent_body["k1_status"] == "ok"
    assert sent_body["k2_status"] == "ok"
    assert sent_body["skipped"] is False

    stored = (
        await env.api.request(
            "GET", _DECISION.format(decision_id=decision["id"])
        )
    ).json()
    assert stored["status"] == "sent"
    assert stored["sent_at"] is not None
    stored_plan = (
        await env.api.request(
            "GET",
            f"/api/projects/{env.project.id}/implementation-plans/{plan['id']}",
        )
    ).json()
    assert stored_plan["status"] == "sent"
    assert stored_plan["sent_at"] is not None
    assert stored_plan["items"][0]["id"] == item["id"]
    assert stored_plan["version"] == 1

    implemented = await env.api.request(
        "PATCH",
        _DECISION.format(decision_id=decision["id"]),
        {"status": "implemented", "reason": "работы приняты"},
    )
    assert implemented.status_code == 200, implemented.text
    assert implemented.json()["status"] == "implemented"
    assert implemented.json()["implemented_at"] is not None

    verified = await env.api.request(
        "PATCH",
        _DECISION.format(decision_id=decision["id"]),
        {"status": "verified", "reason": "проверено"},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "verified"
    assert verified.json()["verified_at"] is not None

    rows = await transitions(env, decision["id"])
    assert [
        (r["from_status"], r["to_status"]) for r in rows
    ] == [
        (None, "proposed"),
        ("proposed", "approved"),
        ("approved", "sent"),
        ("sent", "implemented"),
        ("implemented", "verified"),
    ]
    assert rows[0]["actor_user_id"] == str(env.lead.id)
    assert rows[1]["actor_user_id"] == str(env.gip.id)
    assert rows[1]["reason"] == "согласовано ГИП"
    assert rows[2]["actor_role"] == "GIP"
    assert rows[2]["reason"] == "передать в СОД"
    assert rows[2]["details"]["result"] == "k1_ok"
    assert rows[2]["details"]["k1_status"] == "ok"
    assert rows[2]["details"]["plan_id"] == plan["id"]
    assert rows[2]["details"]["plan_version"] == 1
    assert rows[3]["details"]["result"] == "implemented"
    assert rows[3]["details"]["plan_id"] == plan["id"]
    assert rows[4]["details"]["result"] == "verified"
    for row in rows:
        assert row["created_at"] is not None

    plan_events = await journal(env, entity_type="implementation_plan")
    assert [e["action"] for e in plan_events] == [
        "mark_plan_ready",
        "add_plan_item",
        "create_plan",
    ]
    for entry in plan_events:
        assert entry["entity_id"] == plan["id"]
        assert entry["actor_user_id"] == str(env.gip.id)
        assert entry["actor_role"] == "GIP"
        assert entry["details"]["management_decision_id"] == decision["id"]
        assert entry["details"]["version"] == 1
    assert plan_events[0]["reason"] == "план собран"
    assert plan_events[0]["from_status"] == "draft"
    assert plan_events[0]["to_status"] == "ready"
    assert plan_events[1]["details"]["item_id"] == item["id"]
    assert plan_events[1]["details"]["backlog_item_id"] == str(env.item.id)
    assert plan_events[2]["to_status"] == "draft"
    assert plan_events[2]["details"]["payload_version"] == K1_SCHEMA


@pytest.mark.asyncio(loop_scope="function")
async def test_send_is_idempotent_no_duplicates(spine_session):
    env = await make_env(spine_session)
    decision, plan, _item = await ready_decision_with_plan(env)
    env.api.as_user(env.gip)
    first = await env.api.request(
        "POST",
        f"/api/management-decisions/{decision['id']}/send",
        {"reason": "первая передача"},
    )
    assert first.status_code == 200, first.text
    calls_after_first = len(env.api.port.calls)
    assert calls_after_first == 2

    rows_before = await transitions(env, decision["id"])
    journal_before = await journal(env)
    plans_before = (
        await env.api.request(
            "GET",
            f"/api/projects/{env.project.id}/management-decisions/"
            f"{decision['id']}/implementation-plans",
        )
    ).json()

    env.api.as_user(env.gip)
    repeat = await env.api.request(
        "POST",
        f"/api/management-decisions/{decision['id']}/send",
        {"reason": "повтор"},
    )
    assert repeat.status_code == 200, repeat.text
    body = repeat.json()
    assert body["status"] == "skipped"
    assert body["k1_status"] == "skipped"
    assert body["k2_status"] == "skipped"
    assert body["skipped"] is True
    assert any("уже передано" in d for d in body["diagnostics"])

    assert len(env.api.port.calls) == calls_after_first
    assert await transitions(env, decision["id"]) == rows_before
    assert await journal(env) == journal_before
    plans_after = (
        await env.api.request(
            "GET",
            f"/api/projects/{env.project.id}/management-decisions/"
            f"{decision['id']}/implementation-plans",
        )
    ).json()
    assert plans_after == plans_before and len(plans_after) == 1
    assert len(rows_before) == 3


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_for_proposed_decision_denied(spine_session):
    env = await make_env(spine_session)
    decision = await create_decision(env)
    env.api.as_user(env.gip)

    denied = await env.api.request(
        "POST",
        f"{_PATH.format(project_id=env.project.id)}/"
        f"{decision['id']}/implementation-plans",
        {},
    )
    assert denied.status_code == 409
    assert "утверждённого" in denied.json()["detail"]

    listed = await env.api.request(
        "GET",
        f"{_PATH.format(project_id=env.project.id)}/"
        f"{decision['id']}/implementation-plans",
    )
    assert listed.status_code == 200
    assert listed.json() == []
    assert await journal(env, entity_type="implementation_plan") == []


@pytest.mark.asyncio(loop_scope="function")
async def test_member_ai_role_cannot_send_implement_verify(spine_session):
    env = await make_env(spine_session)
    _decision, _plan, _item = await ready_decision_with_plan(env)
    decision_id = _decision["id"]

    for actor in (env.lead, env.org_head, env.observer):
        env.api.as_user(actor)
        send = await env.api.request(
            "POST", f"/api/management-decisions/{decision_id}/send"
        )
        assert send.status_code == 403
        implemented = await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=decision_id),
            {"status": "implemented"},
        )
        assert implemented.status_code == 403
        verified = await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=decision_id),
            {"status": "verified"},
        )
        assert verified.status_code == 403

    env.api.as_user(env.gip)
    current = (
        await env.api.request(
            "GET", _DECISION.format(decision_id=decision_id)
        )
    ).json()
    assert current["status"] == "approved"
    assert env.api.port.calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_invalid_transitions_are_4xx(spine_session):
    env = await make_env(spine_session)
    decision = await create_decision(env)
    did = decision["id"]
    env.api.as_user(env.gip)

    # proposed → send нельзя
    early_send = await env.api.request(
        "POST", f"/api/management-decisions/{did}/send"
    )
    assert early_send.status_code == 400
    # proposed → implemented/verified нельзя
    for state in ("implemented", "verified"):
        response = await env.api.request(
            "PATCH", _DECISION.format(decision_id=did), {"status": state}
        )
        assert response.status_code == 400

    assert (await approve(env, did)).status_code == 200
    env.api.as_user(env.gip)
    # approved → send без плана: «решение без следа не передаётся»
    no_trace = await env.api.request(
        "POST", f"/api/management-decisions/{did}/send"
    )
    assert no_trace.status_code == 400
    assert "без следа" in no_trace.json()["detail"]
    for state in ("implemented", "verified"):
        response = await env.api.request(
            "PATCH", _DECISION.format(decision_id=did), {"status": state}
        )
        assert response.status_code == 400

    plan = await create_plan(env, did)
    await add_item(env, plan["id"], env.item.id)
    sent = await env.api.request(
        "POST", f"/api/management-decisions/{did}/send"
    )
    assert sent.status_code == 200, sent.text
    # sent → verify (минуя implemented) нельзя
    too_early = await env.api.request(
        "PATCH", _DECISION.format(decision_id=did), {"status": "verified"}
    )
    assert too_early.status_code == 400
    # повторный approve после sent — нельзя (и это не ломает идемпотентность)
    again = await env.api.request(
        "POST", f"/api/management-decisions/{did}/approve"
    )
    assert again.status_code == 400

    assert (
        await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=did),
            {"status": "implemented"},
        )
    ).status_code == 200
    assert (
        await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=did),
            {"status": "implemented"},
        )
    ).status_code == 400
    assert (
        await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=did),
            {"status": "verified"},
        )
    ).status_code == 200
    assert (
        await env.api.request(
            "PATCH",
            _DECISION.format(decision_id=did),
            {"status": "verified"},
        )
    ).status_code == 400


@pytest.mark.asyncio(loop_scope="function")
async def test_implemented_without_sent_plan_rejected(spine_session):
    env = await make_env(spine_session)
    decision = await create_decision(env)
    assert (await approve(env, decision["id"])).status_code == 200
    repo = SqlAlchemyManagementDecisionRepository(spine_session)
    stored = await repo.get(UUID(decision["id"]))
    assert stored is not None
    stored.status = ManagementDecisionStatus.SENT
    stored.sent_at = datetime.now(UTC)
    await repo.save(stored)

    env.api.as_user(env.gip)
    response = await env.api.request(
        "PATCH",
        _DECISION.format(decision_id=decision["id"]),
        {"status": "implemented"},
    )
    assert response.status_code == 400
    assert "без переданного плана" in response.json()["detail"]


@pytest.mark.asyncio(loop_scope="function")
async def test_update_draft_only_proposed_and_journaled(spine_session):
    env = await make_env(spine_session)
    decision = await create_decision(env)
    did = decision["id"]
    url = _PATH.format(project_id=env.project.id) + f"/{did}"

    env.api.as_user(env.lead)
    updated = await env.api.request(
        "PATCH",
        url,
        {
            "formulation": "Уточнённая формулировка решения этапа",
            "basis": "bi_slice",
            "reason": "уточнение по срезу",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["formulation"] == "Уточнённая формулировка решения этапа"
    assert body["basis"] == "bi_slice"
    assert body["status"] == "proposed"
    assert body["basis_ref"] == "правило-1"  # не передан — не изменился

    events = await journal(
        env, entity_type="management_decision", action="update_decision_draft"
    )
    assert len(events) == 1
    entry = events[0]
    assert entry["entity_id"] == did
    assert entry["actor_user_id"] == str(env.lead.id)
    assert entry["actor_role"] == "GROUP_LEAD"
    assert entry["reason"] == "уточнение по срезу"
    assert entry["from_status"] == "proposed"
    assert entry["to_status"] == "proposed"
    assert entry["details"]["changed"] == ["formulation", "basis"]
    assert entry["details"]["formulation"] == (
        "Уточнённая формулировка решения этапа"
    )
    assert entry["details"]["basis"] == "bi_slice"

    # повтор тем же телом — без изменений и без новой записи журнала
    same = await env.api.request(
        "PATCH",
        url,
        {
            "formulation": "Уточнённая формулировка решения этапа",
            "basis": "bi_slice",
            "reason": "повтор",
        },
    )
    assert same.status_code == 200
    assert (
        len(
            await journal(
                env,
                entity_type="management_decision",
                action="update_decision_draft",
            )
        )
        == 1
    )

    # OBSERVER — 403
    env.api.as_user(env.observer)
    forbidden = await env.api.request(
        "PATCH", url, {"formulation": "Наблюдатель не может править черновик"}
    )
    assert forbidden.status_code == 403

    # после утверждения черновик не редактируется — 409
    assert (await approve(env, did)).status_code == 200
    env.api.as_user(env.lead)
    after = await env.api.request(
        "PATCH", url, {"formulation": "Правка после утверждения невозможна"}
    )
    assert after.status_code == 409
    assert "proposed" in after.json()["detail"]


@pytest.mark.asyncio(loop_scope="function")
async def test_from_proposal_trace_only_with_proposal_id(spine_session):
    env = await make_env(spine_session)
    plain = await create_decision(env)
    rows = await transitions(env, plain["id"])
    assert rows[0]["proposal_id"] is None
    assert "proposal_id" not in rows[0]["details"]

    # Реальное предложение проекта: цель без решения → правило
    # goal_без_решения. Детерминированный id считается тем же сервисом.
    goal_repo = SqlAlchemyGoalRepository(spine_session)
    await goal_repo.save(
        Goal(project_id=env.project.id, formulation="Цель для предложения решения")
    )
    proposals = await DecisionProposalService(
        goal_repo=goal_repo,
        decision_repo=SqlAlchemyDecisionRepository(spine_session),
        journal_repo=SqlAlchemyDecisionJournalRepository(spine_session),
    ).propose_decisions(env.project.id)
    assert proposals, "проект с целью без решения обязан дать предложение"
    proposal_id = proposals[0].id
    sourced = await create_decision(
        env, proposal_id=str(proposal_id), reason="из предложения"
    )
    rows2 = await transitions(env, sourced["id"])
    assert rows2[0]["proposal_id"] == str(proposal_id)
    assert rows2[0]["details"]["proposal_id"] == str(proposal_id)
    assert rows2[0]["reason"] == "из предложения"
    by_proposal = await journal(env, proposal_id=str(proposal_id))
    assert [e["entity_id"] for e in by_proposal] == [sourced["id"]]


@pytest.mark.asyncio(loop_scope="function")
async def test_from_unknown_proposal_rejected_404_without_trace(spine_session):
    """Несуществующий proposal_id → 404: ни решения, ни записи журнала."""
    env = await make_env(spine_session)
    env.api.as_user(env.lead)
    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(env.stage.id, proposal_id=str(uuid4())),
    )
    assert response.status_code == 404, response.text
    assert "не найдено" in response.json()["detail"]
    listed = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id)
    )
    assert listed.json() == []
    assert await journal(env) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_from_foreign_proposal_rejected_404_without_trace(spine_session):
    """proposal_id предложения чужого проекта → 404, следа «из предложения» нет."""
    env = await make_env(spine_session)
    other = await seed_project(spine_session)
    goal_repo = SqlAlchemyGoalRepository(spine_session)
    await goal_repo.save(
        Goal(project_id=other.id, formulation="Цель чужого проекта")
    )
    foreign = await DecisionProposalService(
        goal_repo=goal_repo,
        decision_repo=SqlAlchemyDecisionRepository(spine_session),
        journal_repo=SqlAlchemyDecisionJournalRepository(spine_session),
    ).propose_decisions(other.id)
    assert foreign, "чужой проект обязан дать своё предложение"

    env.api.as_user(env.lead)
    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(env.stage.id, proposal_id=str(foreign[0].id)),
    )
    assert response.status_code == 404, response.text
    assert "не найдено" in response.json()["detail"]
    listed = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id)
    )
    assert listed.json() == []
    assert await journal(env) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_from_rejected_proposal_conflict_409(spine_session):
    env = await make_env(spine_session)
    rejected_id = uuid4()
    await SqlAlchemyDecisionJournalRepository(spine_session).save(
        DecisionJournalEntry(
            project_id=env.project.id,
            action=ACTION_REJECT_PROPOSAL,
            entity_type=ENTITY_DECISION_PROPOSAL,
            entity_id=rejected_id,
            proposal_id=rejected_id,
            actor_user_id=env.gip.id,
            actor_role="GIP",
            reason="не актуально",
        )
    )
    env.api.as_user(env.lead)
    response = await env.api.request(
        "POST",
        _PATH.format(project_id=env.project.id),
        decision_body(env.stage.id, proposal_id=str(rejected_id)),
    )
    assert response.status_code == 409
    assert "отклонено" in response.json()["detail"]
    listed = await env.api.request(
        "GET", _PATH.format(project_id=env.project.id)
    )
    assert listed.json() == []


@pytest.mark.asyncio(loop_scope="function")
async def test_cross_project_idor_returns_404(spine_session):
    env = await make_env(spine_session)
    decision, plan, _item = await ready_decision_with_plan(env)
    other = await seed_project(spine_session)
    did = decision["id"]
    pid = plan["id"]

    # чужой проект (актор не член) → 404 NOT_FOUND_DETAIL ещё на гварде
    env.api.as_user(env.lead)
    foreign_calls = (
        ("GET", f"/api/projects/{other.id}/management-decisions", None),
        (
            "PATCH",
            f"/api/projects/{other.id}/management-decisions/{did}",
            {"formulation": "Правка чужого черновика невозможна"},
        ),
        ("GET", f"/api/projects/{other.id}/implementation-plans/{pid}", None),
    )
    for method, path, body in foreign_calls:
        response = await env.api.request(method, path, body)
        assert response.status_code == 404, (path, response.text)
        assert response.json()["detail"] == NOT_FOUND_DETAIL

    # актор — администратор (доступ к обоим проектам): сущность чужого
    # проекта в адресе другого → 404, а не утечка
    env.api.as_user(env.admin)
    for method, path, body in (
        (
            "PATCH",
            f"/api/projects/{other.id}/management-decisions/{did}",
            {"formulation": "Правка в чужом проекте по адресу другого"},
        ),
        ("GET", f"/api/projects/{other.id}/implementation-plans/{pid}", None),
    ):
        response = await env.api.request(method, path, body)
        assert response.status_code == 404, (path, response.text)

    env.api.as_user(env.admin)
    patched = await env.api.request(
        "PATCH",
        f"/api/projects/{other.id}/implementation-plans/{pid}",
        {"payload_version": "k1-v2"},
    )
    assert patched.status_code == 404
    assert (await env.api.request(
        "GET",
        f"/api/management-decisions/{uuid4()}",
    )).status_code == 404
