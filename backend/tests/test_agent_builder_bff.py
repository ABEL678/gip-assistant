"""Тесты BFF `/api/agent-builder/*` (3.5–3.6): доступ, контекст, коды ошибок."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.adapters.api.dependencies import (
    get_agent_builder_service,
    get_current_user,
    get_db_session,
    get_project_member_repo,
    get_project_repo,
)
from backend.src.adapters.api.errors import register_agent_builder_exception_handlers
from backend.src.adapters.api.routes.agent_builder import router
from backend.src.application.dto.agent_builder import AgentBuilderTemplateListResponse
from backend.src.application.use_cases.agent_builder_service import (
    AgentBuilderService,
)
from backend.src.domain.ports.agent_builder_port import (
    AgentBuilderEventPage,
    AgentBuilderGraph,
    AgentBuilderGraphList,
    AgentBuilderRun,
    AgentBuilderRunList,
    AgentBuilderTemplateList,
    AgentBuilderTrace,
    AgentBuilderValidationResult,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import (
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)

PROJECT_ID = uuid4()
EXTERNAL_ID = "sod-ext-1"
BASE = "https://sod.example.ru/api/v1"
SOD_TOKEN = "sod-SECRET-token-xyz"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "k7"
SCOPES = {"agent:read", "agent:write", "agent:run", "agent:resume"}


async def _noop(_: float) -> None:
    return None


class FakePort:
    def __init__(self, run=None) -> None:
        self.calls: list[tuple] = []
        self.run = run or {
            "id": "7",
            "status": "queued",
            "context": {"project_external_id": EXTERNAL_ID},
        }
        self.last_request = None
        self.events_page = AgentBuilderEventPage.from_payload(
            {
                "run_id": "7",
                "status": "running",
                "is_terminal": False,
                "events": [{"seq": 1}],
                "next_after_seq": 1,
                "has_more": False,
            }
        )

    async def list_graphs(self):
        self.calls.append(("list_graphs",))
        return AgentBuilderGraphList.from_payload(
            {"schema_version": "agent-builder-v1", "graphs": [{"id": 1}], "count": 1}
        )

    async def get_graph(self, graph_id, version=None):
        self.calls.append(("get_graph", graph_id, version))
        return AgentBuilderGraph.from_payload(
            {"schema_version": "agent-builder-v1", "graph": {"id": graph_id}}
        )

    async def list_templates(self):
        self.calls.append(("list_templates",))
        return AgentBuilderTemplateList.from_payload({"templates": [], "count": 0})

    async def create_graph(self, payload):
        self.calls.append(("create_graph", payload))
        return AgentBuilderGraph.from_payload(
            {"graph": {"id": 1, **payload}}, http_status=201
        )

    async def update_graph(self, graph_id, payload):
        self.calls.append(("update_graph", graph_id, payload))
        return AgentBuilderGraph.from_payload({"graph": {"id": graph_id}, "version": 2})

    async def validate_graph(self, payload):
        self.calls.append(("validate_graph", payload))
        return AgentBuilderValidationResult.from_payload(
            {"valid": False, "errors": [{"code": "x"}], "warnings": []}
        )

    async def create_run(self, request, idempotency_key):
        self.calls.append(("create_run", idempotency_key))
        self.last_request = request
        return AgentBuilderRun.from_payload({"run": {"id": "7"}}, http_status=201)

    async def list_runs(self, status=None, graph=None):
        self.calls.append(("list_runs", status, graph))
        return AgentBuilderRunList.from_payload(
            {"runs": [{"id": "7", "context": {"project_external_id": EXTERNAL_ID}}], "count": 1}
        )

    async def get_run(self, run_id):
        self.calls.append(("get_run", run_id))
        return AgentBuilderRun.from_payload({"run": self.run})

    async def list_run_events(self, run_id, after_seq=0):
        self.calls.append(("list_run_events", run_id, after_seq))
        return self.events_page

    async def get_run_trace(self, run_id):
        self.calls.append(("get_run_trace", run_id))
        return AgentBuilderTrace.from_payload({"run_id": run_id, "spans": []})

    async def cancel_run(self, run_id, payload=None):
        self.calls.append(("cancel_run", run_id))
        return AgentBuilderRun.from_payload({"run": {**self.run, "status": "cancelled"}})

    async def resume_run(self, run_id, payload):
        self.calls.append(("resume_run", run_id, payload))
        return AgentBuilderRun.from_payload({"run": {**self.run, "status": "running"}})


def _app(
    port,
    *,
    actor=None,
    member_project_id=PROJECT_ID,
    mapping=None,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    register_agent_builder_exception_handlers(app)

    @app.get("/ping")
    async def ping() -> dict:
        return {"ok": True}

    app.dependency_overrides[get_current_user] = lambda: actor or make_actor()
    app.dependency_overrides[get_db_session] = empty_session
    app.dependency_overrides[get_project_repo] = project_repo_stub
    app.dependency_overrides[get_project_member_repo] = lambda: member_repo_stub(
        member_project_id
    )
    service = AgentBuilderService(
        port=port,
        project_map={str(PROJECT_ID): EXTERNAL_ID} if mapping is None else mapping,
    )
    app.dependency_overrides[get_agent_builder_service] = lambda: service
    return app


async def _call(app: FastAPI, method: str, path: str, *, json=None, headers=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=json, headers=headers)


def _url(suffix: str) -> str:
    return f"/api/agent-builder/projects/{PROJECT_ID}{suffix}"


@pytest.mark.asyncio
async def test_401_without_auth():
    app = FastAPI()
    app.include_router(router)
    response = await _call(app, "GET", "/api/agent-builder/meta")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_meta_disabled_and_enabled():
    disabled = await _call(_app(None), "GET", "/api/agent-builder/meta")
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    enabled = await _call(_app(FakePort()), "GET", "/api/agent-builder/meta")
    assert enabled.json()["enabled"] is True


@pytest.mark.asyncio
async def test_no_project_access_404_and_no_sod_call():
    port = FakePort()
    app = _app(port, member_project_id=None, actor=make_actor())
    for method, suffix, body in [
        ("GET", "/graphs", None),
        ("POST", "/runs", {"graph_version": 1}),
        ("GET", "/runs/7/events", None),
    ]:
        response = await _call(
            app, method, _url(suffix), json=body, headers={"Idempotency-Key": "k"}
        )
        assert response.status_code == 404, suffix
    assert port.calls == []


@pytest.mark.asyncio
async def test_readonly_role_cannot_write_but_can_read():
    port = FakePort()
    app = _app(port, actor=make_actor(role=UserRole.OBSERVER))
    assert (await _call(app, "GET", _url("/graphs"))).status_code == 200
    assert (await _call(app, "GET", _url("/runs/7"))).status_code == 200
    calls_before = list(port.calls)
    for method, suffix, body, headers in [
        ("POST", "/graphs", {"name": "G", "graph": {}}, None),
        ("PUT", "/graphs/1", {"graph_json": {}, "base_version": 1}, None),
        ("POST", "/validate", {"graph_json": {}}, None),
        ("POST", "/runs", {"graph_version": 1}, {"Idempotency-Key": "k"}),
        ("POST", "/runs/7/cancel", None, None),
        ("POST", "/runs/7/resume", {"decision": "approve"}, None),
    ]:
        response = await _call(app, method, _url(suffix), json=body, headers=headers)
        assert response.status_code == 403, (method, suffix)
    assert port.calls == calls_before


@pytest.mark.asyncio
async def test_create_run_injects_server_context_and_key():
    port = FakePort()
    actor = make_actor(role=UserRole.GIP)
    actor.email = "gip@example.com"
    app = _app(port, actor=actor)
    response = await _call(
        app,
        "POST",
        _url("/runs"),
        json={"graph_version": 2, "input": {"q": "x"}},
        headers={"Idempotency-Key": "idem-1"},
    )
    assert response.status_code == 201
    assert port.calls == [("create_run", "idem-1")]
    assert port.last_request.to_dict() == {
        "graph_version": 2,
        "input": {"q": "x"},
        "context": {
            "source": "gip",
            "project_external_id": EXTERNAL_ID,
            "actor_external_id": str(actor.id),
            "on_behalf_of": "gip@example.com",
        },
    }


@pytest.mark.asyncio
async def test_create_run_requires_idempotency_key():
    port = FakePort()
    response = await _call(
        _app(port), "POST", _url("/runs"), json={"graph_version": 1}
    )
    assert response.status_code == 422
    assert port.calls == []


@pytest.mark.asyncio
async def test_replay_status_200_from_created_run():
    port = FakePort()

    async def create_run(request, idempotency_key):
        return AgentBuilderRun.from_payload({"run": {"id": "7"}}, http_status=200)

    port.create_run = create_run
    response = await _call(
        _app(port),
        "POST",
        _url("/runs"),
        json={"graph_version": 1},
        headers={"Idempotency-Key": "k"},
    )
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        {"project_external_id": "other"},
        {"actor_external_id": "other"},
        {"context": {"source": "gip", "project_external_id": "other"}},
        {"source": "sod"},
    ],
)
async def test_body_cannot_override_project(extra):
    port = FakePort()
    response = await _call(
        _app(port),
        "POST",
        _url("/runs"),
        json={"graph_version": 1, **extra},
        headers={"Idempotency-Key": "k"},
    )
    assert response.status_code == 422
    assert port.calls == []


@pytest.mark.asyncio
async def test_unbound_project_409_without_sod_call():
    port = FakePort()
    response = await _call(
        _app(port, mapping={}),
        "POST",
        _url("/runs"),
        json={"graph_version": 1},
        headers={"Idempotency-Key": "k"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "project_not_bound"
    assert port.calls == []


@pytest.mark.asyncio
async def test_disabled_integration_503_without_network():
    app = _app(None)
    response = await _call(app, "GET", _url("/graphs"))
    assert response.status_code == 503
    assert response.json()["code"] == "agent_builder_disabled"
    run_response = await _call(
        app, "POST", _url("/runs"), json={"graph_version": 1}, headers={"Idempotency-Key": "k"}
    )
    assert run_response.status_code == 503
    # Остальные разделы GIP не затронуты.
    assert (await _call(app, "GET", "/ping")).status_code == 200


@pytest.mark.asyncio
async def test_graphs_update_validate_and_events_forwarding():
    port = FakePort()
    app = _app(port)
    assert (await _call(app, "GET", _url("/graphs"))).status_code == 200
    updated = await _call(
        app,
        "PUT",
        _url("/graphs/1"),
        json={"graph_json": {"nodes": []}, "base_version": 2},
    )
    assert updated.status_code == 200
    validated = await _call(
        app, "POST", _url("/validate"), json={"graph_json": {"nodes": []}}
    )
    assert validated.status_code == 200 and validated.json()["valid"] is False
    events = await _call(app, "GET", _url("/runs/7/events?after_seq=5"))
    assert events.status_code == 200
    assert events.json()["next_after_seq"] == 1
    assert ("get_graph", "1", None) not in port.calls
    assert ("update_graph", "1", {"graph_json": {"nodes": []}, "base_version": 2}) in port.calls
    assert ("list_run_events", "7", 5) in port.calls
    assert ("validate_graph", {"graph_json": {"nodes": []}}) in port.calls
    graph = await _call(app, "GET", _url("/graphs/1?version=3"))
    assert graph.status_code == 200
    assert ("get_graph", "1", 3) in port.calls


@pytest.mark.asyncio
async def test_cancel_and_resume_forward_initiator():
    port = FakePort()
    actor = make_actor(role=UserRole.GIP)
    actor.email = "gip@example.com"
    app = _app(port, actor=actor)
    cancel = await _call(app, "POST", _url("/runs/7/cancel"))
    assert cancel.status_code == 200
    assert cancel.json()["run"]["status"] == "cancelled"
    resume = await _call(
        app, "POST", _url("/runs/7/resume"), json={"decision": "approve"}
    )
    assert resume.status_code == 200
    resume_payload = [c for c in port.calls if c[0] == "resume_run"][0][2]
    assert resume_payload == {
        "decision": "approve",
        "actor_external_id": str(actor.id),
        "on_behalf_of": "gip@example.com",
    }


@pytest.mark.asyncio
async def test_foreign_run_404_no_proxy():
    port = FakePort(
        run={"id": "7", "context": {"project_external_id": "other"}}
    )
    app = _app(port)
    response = await _call(app, "GET", _url("/runs/7/events"))
    assert response.status_code == 404
    assert [c[0] for c in port.calls] == ["get_run"]


@pytest.mark.asyncio
async def test_foreign_run_404_all_proxied_ops():
    """Чужой запуск (другой project_external_id): 404 на всех операциях, в СОД — только get_run."""
    port = FakePort(
        run={
            "id": "7",
            "status": "paused_human",
            "context": {"project_external_id": "other"},
        }
    )
    app = _app(port, actor=make_actor(role=UserRole.GIP))
    for method, suffix, body in [
        ("GET", "/runs/7", None),
        ("GET", "/runs/7/events", None),
        ("GET", "/runs/7/trace", None),
        ("POST", "/runs/7/cancel", None),
        ("POST", "/runs/7/resume", {"decision": "approve"}),
    ]:
        response = await _call(app, method, _url(suffix), json=body)
        assert response.status_code == 404, (method, suffix)
    assert [c[0] for c in port.calls] == ["get_run"] * 5


@pytest.mark.asyncio
async def test_no_project_access_404_all_project_routes_without_sod_call():
    """Нет доступа к проекту GIP: 404 на всех проектных маршрутах, СОД не вызывается."""
    port = FakePort()
    app = _app(port, member_project_id=None, actor=make_actor(role=UserRole.GIP))
    routes = [
        ("GET", "/graphs", None, None),
        ("POST", "/graphs", {"name": "G", "graph": {}}, None),
        ("GET", "/graphs/1", None, None),
        ("PUT", "/graphs/1", {"graph_json": {}, "base_version": 1}, None),
        ("GET", "/templates", None, None),
        ("POST", "/validate", {"graph_json": {}}, None),
        ("POST", "/runs", {"graph_version": 1}, {"Idempotency-Key": "k"}),
        ("GET", "/runs", None, None),
        ("GET", "/runs/7", None, None),
        ("GET", "/runs/7/events", None, None),
        ("GET", "/runs/7/trace", None, None),
        ("POST", "/runs/7/cancel", None, None),
        ("POST", "/runs/7/resume", {"decision": "approve"}, None),
    ]
    for method, suffix, body, headers in routes:
        response = await _call(app, method, _url(suffix), json=body, headers=headers)
        assert response.status_code == 404, (method, suffix)
    assert port.calls == []


@pytest.mark.asyncio
async def test_no_catch_all_proxy_route():
    app = _app(FakePort())
    paths = [getattr(route, "path", "") for route in app.routes]
    assert not any("{path:path}" in path or "{full_path" in path for path in paths)
    response = await _call(app, "GET", _url("/graphs/1/admin"))
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_templates_passthrough_27_institute_and_legacy_3():
    """BFF отдаёт шаблоны СОД без изменений: 27 (3 builtin + 24 institute) и старые 3."""
    fixture = json.loads((FIXTURES / "templates.response.json").read_text(encoding="utf-8"))
    legacy = {
        "schema_version": "agent-builder-v1",
        "templates": [t for t in fixture["templates"] if t["id"].startswith("builtin:")],
        "count": 3,
    }
    for payload in (fixture, legacy):

        def handler(request: httpx.Request, payload=payload) -> httpx.Response:
            assert request.method == "GET"
            assert request.url.path == "/api/v1/agent-builder/templates/"
            return httpx.Response(200, json=payload)

        app = _app(_real_port(handler))
        response = await _call(app, "GET", _url("/templates"))
        assert response.status_code == 200
        body = response.json()
        assert body == payload
        assert body["schema_version"] == "agent-builder-v1"
        assert body["count"] == len(body["templates"])

    response = await _call(app, "GET", _url("/templates"))
    assert response.json()["count"] == 3
    # DTO-схема BFF (response_model) не срезает metadata институтских карточек.
    validated = AgentBuilderTemplateListResponse.model_validate(fixture)
    assert validated.count == 27
    assert sum(1 for t in validated.templates if "metadata" in t) == 24


def _real_port(handler):
    return AgentBuilderClient(
        base_url=BASE,
        api_token=SOD_TOKEN,
        scopes=SCOPES,
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=_noop,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "payload", "expected_status", "expected_code"),
    [
        (401, {"code": "unauthorized", "error": SOD_TOKEN}, 403, "agent_builder_forbidden"),
        (403, {"code": "forbidden", "error": "no scope"}, 403, "agent_builder_forbidden"),
        (404, {"code": "graph_not_found", "error": "нет"}, 404, "agent_builder_not_found"),
        (422, {"code": "validation_error", "errors": {"x": ["bad"]}}, 422, "agent_builder_validation_error"),
        (409, {"code": "state_conflict", "details": {"reason": "run_not_paused"}}, 409, "agent_builder_conflict"),
        (503, {"code": "unavailable", "error": "down"}, 503, "agent_builder_unavailable"),
    ],
)
async def test_sod_error_mapping(status, payload, expected_status, expected_code):
    app = _app(_real_port(lambda request: httpx.Response(status, json=payload)))
    response = await _call(app, "GET", _url("/graphs"))
    assert response.status_code == expected_status
    body = response.json()
    assert body["code"] == expected_code
    assert SOD_TOKEN not in response.text
    assert "Traceback" not in response.text


@pytest.mark.asyncio
async def test_422_invalid_graph_issues_passed_through():
    payload = {
        "code": "invalid_graph",
        "details": {"issues": [{"code": "missing_start", "message": "нет старта"}]},
    }
    app = _app(_real_port(lambda request: httpx.Response(422, json=payload)))
    response = await _call(app, "POST", _url("/validate"), json={"graph_json": {}})
    assert response.status_code == 422
    assert response.json()["issues"] == [
        {"code": "missing_start", "message": "нет старта"}
    ]


@pytest.mark.asyncio
async def test_409_human_timeout_reason():
    payload = {"code": "human_timeout", "details": {"reason": "human_timeout"}}
    app = _app(_real_port(lambda request: httpx.Response(409, json=payload)))
    response = await _call(
        app, "POST", _url("/runs/7/resume"), json={"decision": "approve"}
    )
    assert response.status_code == 409
    body = response.json()
    assert body["sod_code"] == "human_timeout"
    assert body["reason"] == "human_timeout"


@pytest.mark.asyncio
async def test_timeout_maps_to_504_without_leaking_token():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    app = _app(_real_port(handler))
    response = await _call(app, "GET", _url("/graphs"))
    assert response.status_code == 504
    body = response.json()
    assert body["code"] == "agent_builder_timeout"
    assert SOD_TOKEN not in response.text
    assert "ReadTimeout" not in response.text


@pytest.mark.asyncio
async def test_success_response_never_contains_service_token():
    payload = {"schema_version": "agent-builder-v1", "graphs": [], "count": 0}
    app = _app(_real_port(lambda request: httpx.Response(200, json=payload)))
    response = await _call(app, "GET", _url("/graphs"))
    assert response.status_code == 200
    assert response.json()["graphs"] == []
    assert SOD_TOKEN not in response.text
    assert "authorization" not in response.text.lower()
