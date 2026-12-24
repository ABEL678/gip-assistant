"""Стык G-B07 × G-B08: организация/членство на маршрутах решений и планов.

Реальная тестовая БД и живые гварды (`decision_api_utils.DecisionApi`):
* чужая организация с членством в проекте → 404 на всех новых и прежних
  маршрутах решения/плана/журнала (членство чужой организации доступа не даёт);
* `organization_id = NULL` у не-администратора → 404;
* `ORG_HEAD` своей организации без членства — читает и создаёт черновик
  (G-B07), но план/переходы `approve`/`send` — 403 (G-B08: только ГИП/ADMIN);
* прочий не-ADMIN той же организации без членства → 404 (членство не
  ослаблено новыми маршрутами);
* `ADMIN` без организации — глобальная роль владельца: проходит весь контур;
* IDOR через чужой `project_id` в пути (решение/план/строка другого проекта
  той же организации) → 404.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.db.models.organization import (
    Organization as OrganizationModel,
)
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
from backend.tests.decision_api_utils import (
    item_body,
    make_env,
    ready_decision_with_plan,
    seed_member,
)
from backend.tests.spine_test_utils import seed_project, seed_user

_DECISIONS = "/api/projects/{project_id}/management-decisions"
_DECISION = "/api/management-decisions/{decision_id}"
_PLANS = "/api/projects/{project_id}/management-decisions/{decision_id}/implementation-plans"
_PLAN = "/api/projects/{project_id}/implementation-plans/{plan_id}"
_ITEMS = "/api/projects/{project_id}/implementation-plans/{plan_id}/items"


def _not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def _new_org(session) -> OrganizationModel:
    org = OrganizationModel(name=f"G-B07xB08 org {uuid4().hex[:8]}")
    session.add(org)
    await session.flush()
    return org


async def _actor(session, role: UserRole, organization_id):
    user = await seed_user(session, role)
    user.organization_id = organization_id
    await session.flush()
    return user


@pytest.mark.asyncio(loop_scope="function")
async def test_foreign_org_member_gets_404_on_decision_plan_and_journal(
    spine_session,
):
    env = await make_env(spine_session)
    decision, plan, item = await ready_decision_with_plan(env)
    pid, did, plan_id, item_id = env.project.id, decision["id"], plan["id"], item["id"]

    other_org = await _new_org(spine_session)
    # Членство в проекте есть, но организация пользователя чужая — G-B07 deny.
    stranger = await _actor(spine_session, UserRole.GIP, other_org.id)
    await seed_member(
        spine_session, env.project.id, stranger, ProjectMemberRole.GROUP_LEAD
    )

    env.api.as_user(stranger)
    cases = [
        ("GET", _DECISIONS.format(project_id=pid), None),
        (
            "POST",
            _DECISIONS.format(project_id=pid),
            {"release_stage_id": str(env.stage.id), "formulation": "Чужой черновик решения", "basis": "rule"},
        ),
        (
            "PATCH",
            f"{_DECISIONS.format(project_id=pid)}/{did}",
            {"formulation": "Чужое изменение черновика"},
        ),
        ("GET", _PLANS.format(project_id=pid, decision_id=did), None),
        ("POST", _PLANS.format(project_id=pid, decision_id=did), {}),
        ("GET", _PLAN.format(project_id=pid, plan_id=plan_id), None),
        (
            "PATCH",
            _PLAN.format(project_id=pid, plan_id=plan_id),
            {"payload_version": "k1-v2"},
        ),
        ("POST", f"{_PLAN.format(project_id=pid, plan_id=plan_id)}/ready", {}),
        (
            "POST",
            _ITEMS.format(project_id=pid, plan_id=plan_id),
            item_body(env.item.id),
        ),
        (
            "PATCH",
            f"{_ITEMS.format(project_id=pid, plan_id=plan_id)}/{item_id}",
            {"man_hours": "55.50"},
        ),
        (
            "DELETE",
            f"{_ITEMS.format(project_id=pid, plan_id=plan_id)}/{item_id}",
            None,
        ),
        ("GET", _DECISION.format(decision_id=did), None),
        ("GET", f"{_DECISION.format(decision_id=did)}/transitions", None),
        ("POST", f"{_DECISION.format(decision_id=did)}/approve", None),
        ("POST", f"{_DECISION.format(decision_id=did)}/send", None),
        (
            "PATCH",
            _DECISION.format(decision_id=did),
            {"status": "implemented"},
        ),
        (
            "GET",
            f"/api/management-decisions?release_stage_id={env.stage.id}",
            None,
        ),
        ("GET", f"/api/projects/{pid}/decision-journal", None),
    ]
    for method, path, body in cases:
        response = await env.api.request(method, path, body)
        assert response.status_code == 404, (method, path, response.text)
        assert response.json()["detail"] == NOT_FOUND_DETAIL, (method, path)

    # Ничего не изменилось: решение всё ещё approved, план ready, строка цела.
    env.api.as_user(env.gip)
    assert (await env.api.request("GET", _DECISION.format(decision_id=did))).json()["status"] == "approved"
    plans = (await env.api.request("GET", _PLANS.format(project_id=pid, decision_id=did))).json()
    assert len(plans) == 1 and plans[0]["status"] == "ready"
    restored = await env.api.request("GET", _PLAN.format(project_id=pid, plan_id=plan_id))
    assert restored.json()["items"][0]["man_hours"] == item["man_hours"]


@pytest.mark.asyncio(loop_scope="function")
async def test_null_org_non_admin_member_gets_404_on_new_routes(spine_session):
    env = await make_env(spine_session)
    decision, plan, _item = await ready_decision_with_plan(env)
    pid, did, plan_id = env.project.id, decision["id"], plan["id"]

    null_org = await seed_user(spine_session, UserRole.GIP)
    assert null_org.organization_id is None
    await seed_member(
        spine_session, env.project.id, null_org, ProjectMemberRole.GROUP_LEAD
    )

    env.api.as_user(null_org)
    for method, path, body in [
        ("GET", _DECISIONS.format(project_id=pid), None),
        ("POST", _DECISIONS.format(project_id=pid), {"release_stage_id": str(env.stage.id), "formulation": "Черновик без организации", "basis": "rule"}),
        ("GET", _PLAN.format(project_id=pid, plan_id=plan_id), None),
        ("GET", _DECISION.format(decision_id=did), None),
        ("PATCH", _PLAN.format(project_id=pid, plan_id=plan_id), {"payload_version": "k1-v2"}),
        ("POST", _PLANS.format(project_id=pid, decision_id=did), {}),
    ]:
        _not_found(await env.api.request(method, path, body))


@pytest.mark.asyncio(loop_scope="function")
async def test_org_head_same_org_without_membership_reads_and_drafts_but_not_plans(
    spine_session,
):
    env = await make_env(spine_session)
    decision, plan, _item = await ready_decision_with_plan(env)
    pid, did, plan_id = env.project.id, decision["id"], plan["id"]

    # ORG_HEAD своей организации без членства в проекте (G-B07: доступ к своим).
    org_head = await _actor(
        spine_session, UserRole.ORG_HEAD, env.project.organization_id
    )
    env.api.as_user(org_head)
    assert (await env.api.request("GET", _DECISIONS.format(project_id=pid))).status_code == 200
    assert (await env.api.request("GET", _DECISION.format(decision_id=did))).status_code == 200
    assert (await env.api.request("GET", _PLANS.format(project_id=pid, decision_id=did))).status_code == 200
    assert (await env.api.request("GET", _PLAN.format(project_id=pid, plan_id=plan_id))).status_code == 200

    created = await env.api.request(
        "POST",
        _DECISIONS.format(project_id=pid),
        {"release_stage_id": str(env.stage.id), "formulation": "Черновик руководителя организации", "basis": "rule"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "proposed"

    # G-B08: план и переходы «вниз» — только ГИП/ADMIN; ORG_HEAD → 403.
    for method, path, body in [
        ("POST", _PLANS.format(project_id=pid, decision_id=did), {}),
        ("POST", f"{_PLAN.format(project_id=pid, plan_id=plan_id)}/ready", {}),
        ("POST", f"{_DECISION.format(decision_id=did)}/approve", None),
        ("POST", f"{_DECISION.format(decision_id=did)}/send", None),
    ]:
        response = await env.api.request(method, path, body)
        assert response.status_code == 403, (method, path, response.text)

    # Прочий не-ADMIN той же организации без членства → 404 (членство не ослаблено).
    peer = await _actor(spine_session, UserRole.GIP, env.project.organization_id)
    env.api.as_user(peer)
    _not_found(await env.api.request("GET", _DECISIONS.format(project_id=pid)))
    _not_found(await env.api.request("GET", _PLAN.format(project_id=pid, plan_id=plan_id)))
    _not_found(await env.api.request("POST", f"{_DECISION.format(decision_id=did)}/approve"))


@pytest.mark.asyncio(loop_scope="function")
async def test_admin_without_org_passes_full_decision_and_plan_contour(
    spine_session,
):
    env = await make_env(spine_session)
    assert env.admin.organization_id is None
    env.api.as_user(env.admin)

    created = await env.api.request(
        "POST",
        _DECISIONS.format(project_id=env.project.id),
        {"release_stage_id": str(env.stage.id), "formulation": "Черновик администратора без организации", "basis": "rule"},
    )
    assert created.status_code == 201, created.text
    did = created.json()["id"]
    approved = await env.api.request("POST", f"{_DECISION.format(decision_id=did)}/approve")
    assert approved.status_code == 200, approved.text
    plan = await env.api.request(
        "POST", _PLANS.format(project_id=env.project.id, decision_id=did), {}
    )
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    item = await env.api.request(
        "POST",
        _ITEMS.format(project_id=env.project.id, plan_id=plan_id),
        item_body(env.item.id),
    )
    assert item.status_code == 201, item.text
    ready = await env.api.request(
        "POST", f"{_PLAN.format(project_id=env.project.id, plan_id=plan_id)}/ready"
    )
    assert ready.status_code == 200, ready.text
    assert ready.json()["status"] == "ready"


@pytest.mark.asyncio(loop_scope="function")
async def test_idor_other_project_path_same_org_returns_404(spine_session):
    env = await make_env(spine_session)
    decision, plan, item = await ready_decision_with_plan(env)
    did, plan_id, item_id = decision["id"], plan["id"], item["id"]

    other = await seed_project(spine_session)
    other.organization_id = env.project.organization_id
    await spine_session.flush()

    env.api.as_user(env.admin)
    for method, path, body in [
        ("PATCH", f"/api/projects/{other.id}/management-decisions/{did}", {"formulation": "Чужой проект в пути"}),
        ("GET", f"/api/projects/{other.id}/management-decisions/{did}/implementation-plans", None),
        ("GET", f"/api/projects/{other.id}/implementation-plans/{plan_id}", None),
        ("PATCH", f"/api/projects/{other.id}/implementation-plans/{plan_id}", {"payload_version": "k1-v2"}),
        ("POST", f"/api/projects/{other.id}/implementation-plans/{plan_id}/ready", {}),
        ("POST", f"/api/projects/{other.id}/implementation-plans/{plan_id}/items", item_body(env.item2.id)),
        ("PATCH", f"/api/projects/{other.id}/implementation-plans/{plan_id}/items/{item_id}", {"man_hours": "55.50"}),
        ("DELETE", f"/api/projects/{other.id}/implementation-plans/{plan_id}/items/{item_id}", None),
    ]:
        response = await env.api.request(method, path, body)
        # 404 и для «чужих» в пути решения/плана (IDOR): обработчик отвечает
        # неотличимо от несуществующего объекта — тело может называть объект.
        assert response.status_code == 404, (method, path, response.text)


@pytest.mark.asyncio(loop_scope="function")
async def test_org_head_with_membership_creates_draft_but_plans_and_transitions_403(
    spine_session,
):
    """ORG_HEAD (членство в проекте есть): черновик — 201; approve/план — 403."""
    env = await make_env(spine_session)
    env.api.as_user(env.org_head)
    assert env.org_head.organization_id == env.project.organization_id
    created = await env.api.request(
        "POST",
        _DECISIONS.format(project_id=env.project.id),
        {"release_stage_id": str(env.stage.id), "formulation": "Черновик ОРГ-руководителя с членством", "basis": "rule"},
    )
    assert created.status_code == 201, created.text
    did = created.json()["id"]
    assert (await env.api.request("GET", _DECISIONS.format(project_id=env.project.id))).status_code == 200
    for method, path, body in [
        ("POST", f"{_DECISION.format(decision_id=did)}/approve", None),
        ("POST", f"{_DECISION.format(decision_id=did)}/send", None),
        ("PATCH", f"{_DECISION.format(decision_id=did)}", {"status": "implemented"}),
    ]:
        response = await env.api.request(method, path, body)
        assert response.status_code == 403, (method, path, response.text)
