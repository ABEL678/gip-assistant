"""HTTP-тесты G-B08: ImplementationPlan и его строки (реальная тестовая БД).

Проверяют: создание версий плана у утверждённого решения, чтение/список,
правку плана и строк (план-периоды, часы, DoD, приоритет, порядок),
удаление строки, валидацию, права ГИП/ADMIN, заморозку после передачи,
ready-переход и журнал изменений плана.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.domain.services.spine_sync_service import K1_SCHEMA
from backend.tests.decision_api_utils import (
    add_item,
    approve,
    create_decision,
    create_plan,
    item_body,
    journal,
    make_env,
)
from backend.tests.spine_test_utils import (
    seed_backlog_item,
    seed_project,
    seed_stage,
)

_PATH = "/api/projects/{project_id}"
_PLAN = "/api/projects/{project_id}/implementation-plans/{plan_id}"
_ITEM = "/api/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}"


async def _approved(env, **overrides):
    decision = await create_decision(env, **overrides)
    response = await approve(env, decision["id"], reason="согласовано ГИП")
    assert response.status_code == 200, response.text
    return decision


async def _sent(env):
    decision = await _approved(env)
    plan = await create_plan(env, decision["id"])
    item = await add_item(env, plan["id"], env.item.id)
    env.api.as_user(env.gip)
    response = await env.api.request(
        "POST", f"/api/management-decisions/{decision['id']}/send"
    )
    assert response.status_code == 200, response.text
    return decision, plan, item


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_versions_item_crud_and_journal(spine_session):
    env = await make_env(spine_session)
    decision = await _approved(env)
    did = decision["id"]

    env.api.as_user(env.gip)
    created = await env.api.request(
        "POST",
        f"{_PATH.format(project_id=env.project.id)}/management-decisions/"
        f"{did}/implementation-plans",
        {"reason": "черновик плана"},
    )
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan["management_decision_id"] == did
    assert plan["version"] == 1
    assert plan["status"] == "draft"
    assert plan["payload_version"] == K1_SCHEMA
    assert plan["items"] == []
    assert plan["created_at"] is not None
    plan_id = plan["id"]

    patched = await env.api.request(
        "PATCH",
        _PLAN.format(project_id=env.project.id, plan_id=plan_id),
        {"payload_version": "k1-v2", "reason": "смена схемы"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["payload_version"] == "k1-v2"
    assert patched.json()["version"] == 1
    update_events = await journal(env, action="update_plan")
    assert len(update_events) == 1
    assert update_events[0]["reason"] == "смена схемы"
    assert update_events[0]["details"]["changed"] == ["payload_version"]
    assert update_events[0]["details"]["payload_version"] == "k1-v2"

    item1 = await add_item(env, plan_id, env.item.id, reason="строка 1")
    item2 = await add_item(
        env, plan_id, env.item2.id, order_index=2, priority=3
    )
    assert item1["id"] != item2["id"]
    assert item1["order_index"] == 1
    assert item2["order_index"] == 2

    detail = await env.api.request(
        "GET", _PLAN.format(project_id=env.project.id, plan_id=plan_id)
    )
    assert detail.status_code == 200
    assert [i["id"] for i in detail.json()["items"]] == [
        item1["id"],
        item2["id"],
    ]

    changed = await env.api.request(
        "PATCH",
        _ITEM.format(
            project_id=env.project.id, plan_id=plan_id, item_id=item1["id"]
        ),
        {
            "man_hours": "55.50",
            "plan_end_date": "2026-03-15",
            "dod_criteria": ["DoD-1", "DoD-2"],
            "priority": 4,
            "order_index": 3,
            "reason": "уточнение сроков",
        },
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["man_hours"] == "55.50"
    assert body["plan_end_date"] == "2026-03-15"
    assert body["dod_criteria"] == ["DoD-1", "DoD-2"]
    assert body["priority"] == 4
    assert body["order_index"] == 3
    item_events = await journal(env, action="update_plan_item")
    assert len(item_events) == 1
    entry = item_events[0]
    assert entry["actor_user_id"] == str(env.gip.id)
    assert entry["reason"] == "уточнение сроков"
    assert entry["details"]["item_id"] == item1["id"]
    assert set(entry["details"]["changed"]) == {
        "man_hours",
        "plan_end_date",
        "dod_criteria",
        "priority",
        "order_index",
    }
    assert entry["details"]["man_hours"] == "55.50"

    # priority: null снимает переопределение приоритета
    cleared = await env.api.request(
        "PATCH",
        _ITEM.format(
            project_id=env.project.id, plan_id=plan_id, item_id=item1["id"]
        ),
        {"priority": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["priority"] is None

    # вторая версия плана: версии растут, старые остаются
    second = await create_plan(env, did)
    assert second["version"] == 2 and second["id"] != plan_id
    listed = await env.api.request(
        "GET",
        f"{_PATH.format(project_id=env.project.id)}/management-decisions/"
        f"{did}/implementation-plans",
    )
    assert listed.status_code == 200
    assert [p["version"] for p in listed.json()] == [2, 1]

    # строка из плана v1 по адресу плана v2 → 404 (IDOR внутри проекта)
    wrong_plan = await env.api.request(
        "PATCH",
        _ITEM.format(
            project_id=env.project.id,
            plan_id=second["id"],
            item_id=item1["id"],
        ),
        {"man_hours": "10"},
    )
    assert wrong_plan.status_code == 404

    deleted = await env.api.request(
        "DELETE",
        _ITEM.format(
            project_id=env.project.id, plan_id=plan_id, item_id=item1["id"]
        ),
        params={"reason": "строка лишняя"},
    )
    assert deleted.status_code == 204, deleted.text
    gone = await env.api.request(
        "DELETE",
        _ITEM.format(
            project_id=env.project.id, plan_id=plan_id, item_id=item1["id"]
        ),
    )
    assert gone.status_code == 404
    detail = await env.api.request(
        "GET", _PLAN.format(project_id=env.project.id, plan_id=plan_id)
    )
    assert [i["id"] for i in detail.json()["items"]] == [item2["id"]]
    remove_events = await journal(env, action="remove_plan_item")
    assert len(remove_events) == 1
    assert remove_events[0]["reason"] == "строка лишняя"
    assert remove_events[0]["details"]["item_id"] == item1["id"]


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_item_validation_errors(spine_session):
    env = await make_env(spine_session)
    decision = await _approved(env)
    plan = await create_plan(env, decision["id"])
    plan_id = plan["id"]
    items_url = (
        f"{_PATH.format(project_id=env.project.id)}/implementation-plans/"
        f"{plan_id}/items"
    )
    env.api.as_user(env.gip)

    bad_period = await env.api.request(
        "POST",
        items_url,
        item_body(
            env.item.id,
            plan_start_date="2026-03-01",
            plan_end_date="2026-02-01",
        ),
    )
    assert bad_period.status_code == 400
    assert "позже окончания" in bad_period.json()["detail"]

    empty_dod = await env.api.request(
        "POST", items_url, item_body(env.item.id, dod_criteria=["   "])
    )
    assert empty_dod.status_code == 400
    missing_dod = await env.api.request(
        "POST", items_url, item_body(env.item.id, dod_criteria=[])
    )
    assert missing_dod.status_code == 422
    zero_hours = await env.api.request(
        "POST", items_url, item_body(env.item.id, man_hours="0")
    )
    assert zero_hours.status_code == 422
    bad_priority = await env.api.request(
        "POST", items_url, item_body(env.item.id, priority=9)
    )
    assert bad_priority.status_code == 422
    bad_label = await env.api.request(
        "POST", items_url, item_body(env.item.id, plan_start_date="soon")
    )
    assert bad_label.status_code == 422

    # элемент состава чужого проекта/этапа → 400
    other_project = await seed_project(spine_session)
    other_stage = await seed_stage(spine_session, other_project.id)
    other_item = await seed_backlog_item(
        spine_session, other_project.id, other_stage.id
    )
    foreign_item = await env.api.request(
        "POST", items_url, item_body(other_item.id)
    )
    assert foreign_item.status_code == 400
    plan_events = await journal(env, entity_type="implementation_plan")
    assert [e["action"] for e in plan_events] == ["create_plan"]

    item = await add_item(env, plan_id, env.item.id)
    item_url = _ITEM.format(
        project_id=env.project.id, plan_id=plan_id, item_id=item["id"]
    )
    duplicate = await env.api.request(
        "POST", items_url, item_body(env.item.id)
    )
    assert duplicate.status_code == 409
    assert "уже включён" in duplicate.json()["detail"]

    bad_patch = await env.api.request(
        "PATCH", item_url, {"plan_end_date": "2026-01-01"}
    )
    assert bad_patch.status_code == 400
    bad_patch_dod = await env.api.request(
        "PATCH", item_url, {"dod_criteria": ["  "]}
    )
    assert bad_patch_dod.status_code == 400
    missing = await env.api.request(
        "PATCH",
        _ITEM.format(
            project_id=env.project.id, plan_id=plan_id, item_id=uuid4()
        ),
        {"man_hours": "10"},
    )
    assert missing.status_code == 404
    unknown_plan = await env.api.request(
        "GET",
        _PLAN.format(project_id=env.project.id, plan_id=uuid4()),
    )
    assert unknown_plan.status_code == 404


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_management_is_gip_admin_only(spine_session):
    env = await make_env(spine_session)
    decision = await _approved(env)
    did = decision["id"]
    create_url = (
        f"{_PATH.format(project_id=env.project.id)}/management-decisions/"
        f"{did}/implementation-plans"
    )

    for actor in (env.lead, env.org_head, env.observer):
        env.api.as_user(actor)
        denied = await env.api.request("POST", create_url, {})
        assert denied.status_code == 403, (actor.role, denied.text)

    plan = await create_plan(env, did)
    plan_id = plan["id"]
    item = await add_item(env, plan_id, env.item.id)
    item_url = _ITEM.format(
        project_id=env.project.id, plan_id=plan_id, item_id=item["id"]
    )
    plan_url = _PLAN.format(project_id=env.project.id, plan_id=plan_id)

    for actor in (env.lead, env.org_head, env.observer):
        env.api.as_user(actor)
        assert (
            await env.api.request(
                "POST", f"{plan_url}/items", item_body(env.item2.id)
            )
        ).status_code == 403
        assert (
            await env.api.request(
                "PATCH", plan_url, {"payload_version": "k1-v3"}
            )
        ).status_code == 403
        assert (
            await env.api.request("POST", f"{plan_url}/ready", {})
        ).status_code == 403
        assert (
            await env.api.request("PATCH", item_url, {"man_hours": "10"})
        ).status_code == 403
        assert (
            await env.api.request("DELETE", item_url)
        ).status_code == 403

    # ADMIN (не член проекта) ведёт план
    env.api.as_user(env.admin)
    admin_plan = await env.api.request("POST", create_url, {})
    assert admin_plan.status_code == 201, admin_plan.text
    assert admin_plan.json()["version"] == 2
    assert (
        await env.api.request(
            "GET", _PLAN.format(project_id=env.project.id, plan_id=plan_id)
        )
    ).status_code == 200


@pytest.mark.asyncio(loop_scope="function")
async def test_ready_requires_trace_and_plan_frozen_after_send(spine_session):
    env = await make_env(spine_session)
    decision = await _approved(env)
    did = decision["id"]
    plan = await create_plan(env, did)
    plan_id = plan["id"]
    plan_url = _PLAN.format(project_id=env.project.id, plan_id=plan_id)
    env.api.as_user(env.gip)

    # пустой план готовым не объявить
    empty_ready = await env.api.request("POST", f"{plan_url}/ready", {})
    assert empty_ready.status_code == 400
    assert "план пуст" in empty_ready.json()["detail"]

    item = await add_item(env, plan_id, env.item.id)
    ready = await env.api.request(
        "POST", f"{plan_url}/ready", {"reason": "план собран"}
    )
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["status"] == "ready"
    assert [i["id"] for i in body["items"]] == [item["id"]]

    # повторный ready — идемпотентен, без нового журнала
    again = await env.api.request("POST", f"{plan_url}/ready", {})
    assert again.status_code == 200
    assert again.json()["status"] == "ready"
    assert len(await journal(env, action="mark_plan_ready")) == 1

    sent = await env.api.request(
        "POST", f"/api/management-decisions/{did}/send"
    )
    assert sent.status_code == 200, sent.text

    # после передачи след заморожен
    assert (
        await env.api.request(
            "PATCH", plan_url, {"payload_version": "k1-v9"}
        )
    ).status_code == 409
    assert (
        await env.api.request(
            "POST", f"{plan_url}/items", item_body(env.item2.id)
        )
    ).status_code == 409
    assert (
        await env.api.request(
            "PATCH",
            _ITEM.format(
                project_id=env.project.id, plan_id=plan_id, item_id=item["id"]
            ),
            {"man_hours": "99"},
        )
    ).status_code == 409
    assert (
        await env.api.request(
            "DELETE",
            _ITEM.format(
                project_id=env.project.id, plan_id=plan_id, item_id=item["id"]
            ),
        )
    ).status_code == 409
    new_version = await env.api.request(
        "POST",
        f"{_PATH.format(project_id=env.project.id)}/management-decisions/"
        f"{did}/implementation-plans",
        {},
    )
    assert new_version.status_code == 409

    ready_again = await env.api.request("POST", f"{plan_url}/ready", {})
    assert ready_again.status_code == 200
    assert ready_again.json()["status"] == "sent"
    assert len(await journal(env, action="mark_plan_ready")) == 1

    # implemented/verified — план по-прежнему не редактируется
    assert (
        await env.api.request(
            "PATCH",
            f"/api/management-decisions/{did}",
            {"status": "implemented"},
        )
    ).status_code == 200
    assert (
        await env.api.request(
            "PATCH", plan_url, {"payload_version": "k1-v10"}
        )
    ).status_code == 409
    assert (
        await env.api.request(
            "PATCH",
            _ITEM.format(
                project_id=env.project.id, plan_id=plan_id, item_id=item["id"]
            ),
            {"man_hours": "99"},
        )
    ).status_code == 409


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_route_unknown_and_foreign_entities_404(spine_session):
    env = await make_env(spine_session)
    decision = await _approved(env)
    did = decision["id"]
    plan = await create_plan(env, did)
    other = await seed_project(spine_session)
    env.api.as_user(env.admin)

    # сущность проекта A под адресом проекта B → 404 (доступ у админа есть)
    assert (
        await env.api.request(
            "GET",
            f"/api/projects/{other.id}/management-decisions/{did}/"
            "implementation-plans",
        )
    ).status_code == 404
    assert (
        await env.api.request(
            "POST",
            f"/api/projects/{other.id}/management-decisions/{did}/"
            "implementation-plans",
            {},
        )
    ).status_code == 404
    assert (
        await env.api.request(
            "POST",
            f"/api/projects/{other.id}/implementation-plans/{plan['id']}/ready",
            {},
        )
    ).status_code == 404
    assert (
        await env.api.request(
            "POST",
            f"/api/projects/{other.id}/implementation-plans/{plan['id']}/items",
            item_body(env.item.id),
        )
    ).status_code == 404
    assert (
        await env.api.request(
            "PATCH",
            f"/api/projects/{other.id}/implementation-plans/{plan['id']}",
            {"payload_version": "k1-v2"},
        )
    ).status_code == 404
    assert (
        await env.api.request(
            "DELETE",
            f"/api/projects/{other.id}/implementation-plans/{plan['id']}/items/"
            f"{uuid4()}",
        )
    ).status_code == 404

    # чужой проект для не-админа — унифицированный 404 гварда
    env.api.as_user(env.gip)
    denied = await env.api.request(
        "GET", f"/api/projects/{other.id}/implementation-plans/{plan['id']}"
    )
    assert denied.status_code == 404
    assert denied.json()["detail"] == NOT_FOUND_DETAIL

    # несуществующий план — 404
    env.api.as_user(env.gip)
    missing = await env.api.request(
        "GET", _PLAN.format(project_id=env.project.id, plan_id=UUID(int=0))
    )
    assert missing.status_code == 404
