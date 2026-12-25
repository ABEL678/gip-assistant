"""Use case К7 (3.4): привязка проекта, контекст запуска, периметр запусков."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.src.application.dto.agent_builder import (
    AgentBuilderResumeRequest,
    AgentBuilderRunCreateRequest,
)
from backend.src.application.use_cases.agent_builder_service import (
    AgentBuilderService,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.agent_builder_port import (
    AgentBuilderDisabledError,
    AgentBuilderEventPage,
    AgentBuilderGraph,
    AgentBuilderGraphList,
    AgentBuilderNotFoundError,
    AgentBuilderProjectNotBoundError,
    AgentBuilderRun,
    AgentBuilderRunList,
    AgentBuilderTemplateList,
    AgentBuilderTrace,
    AgentBuilderValidationResult,
)
from backend.src.domain.value_objects.enums import UserRole

PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
EXTERNAL_ID = "sod-ext-1"


def _actor(**overrides) -> User:
    values = {
        "id": UUID("22222222-2222-2222-2222-222222222222"),
        "name": "Иван Петров",
        "email": "ivan@example.com",
        "role": UserRole.GIP,
    }
    values.update(overrides)
    return User(**values)


class FakePort:
    def __init__(self, run=None, runs=None) -> None:
        self.calls: list[tuple] = []
        self.run = run or {
            "id": "7",
            "status": "queued",
            "context": {"project_external_id": EXTERNAL_ID},
        }
        self.runs = runs or []
        self.last_request = None
        self.last_resume_payload = None

    async def list_graphs(self):
        self.calls.append(("list_graphs",))
        return AgentBuilderGraphList.from_payload({"graphs": [], "count": 0})

    async def get_graph(self, graph_id, version=None):
        self.calls.append(("get_graph", graph_id, version))
        return AgentBuilderGraph.from_payload({"graph": {"id": graph_id}})

    async def list_templates(self):
        self.calls.append(("list_templates",))
        return AgentBuilderTemplateList.from_payload({"templates": [], "count": 0})

    async def create_graph(self, payload):
        self.calls.append(("create_graph", payload))
        return AgentBuilderGraph.from_payload({"graph": payload}, http_status=201)

    async def update_graph(self, graph_id, payload):
        self.calls.append(("update_graph", graph_id, payload))
        return AgentBuilderGraph.from_payload({"graph": payload})

    async def validate_graph(self, payload):
        self.calls.append(("validate_graph", payload))
        return AgentBuilderValidationResult.from_payload({"valid": True})

    async def create_run(self, request, idempotency_key):
        self.calls.append(("create_run", idempotency_key))
        self.last_request = request
        return AgentBuilderRun.from_payload({"run": self.run}, http_status=201)

    async def list_runs(self, status=None, graph=None):
        self.calls.append(("list_runs", status, graph))
        return AgentBuilderRunList.from_payload(
            {"schema_version": "agent-builder-v1", "runs": list(self.runs), "count": len(self.runs)}
        )

    async def get_run(self, run_id):
        self.calls.append(("get_run", run_id))
        return AgentBuilderRun.from_payload({"run": self.run})

    async def list_run_events(self, run_id, after_seq=0):
        self.calls.append(("list_run_events", run_id, after_seq))
        return AgentBuilderEventPage.from_payload(
            {"run_id": run_id, "events": [{"seq": 1}], "next_after_seq": 1}
        )

    async def get_run_trace(self, run_id):
        self.calls.append(("get_run_trace", run_id))
        return AgentBuilderTrace.from_payload({"run_id": run_id, "spans": []})

    async def cancel_run(self, run_id, payload=None):
        self.calls.append(("cancel_run", run_id, payload))
        return AgentBuilderRun.from_payload({"run": {**self.run, "status": "cancelled"}})

    async def resume_run(self, run_id, payload):
        self.calls.append(("resume_run", run_id))
        self.last_resume_payload = payload
        return AgentBuilderRun.from_payload({"run": {**self.run, "status": "running"}})


def _service(port=None, mapping=None) -> AgentBuilderService:
    return AgentBuilderService(
        port=port if port is not None else FakePort(),
        project_map={str(PROJECT_ID): EXTERNAL_ID} if mapping is None else mapping,
    )


def _run_request(**overrides) -> AgentBuilderRunCreateRequest:
    values = {"graph_version": 3, "input": {"query": "x"}}
    values.update(overrides)
    return AgentBuilderRunCreateRequest(**values)


def test_build_context_bound_project():
    ctx = _service().build_context(PROJECT_ID, _actor())
    assert ctx.to_dict() == {
        "source": "gip",
        "project_external_id": EXTERNAL_ID,
        "actor_external_id": "22222222-2222-2222-2222-222222222222",
        "on_behalf_of": "ivan@example.com",
    }


def test_on_behalf_of_fallbacks():
    service = _service()
    assert service.on_behalf_of(_actor(email=None)) == "Иван Петров"
    assert (
        service.on_behalf_of(_actor(email=None, name=""))
        == "22222222-2222-2222-2222-222222222222"
    )


@pytest.mark.asyncio
async def test_unbound_project_raises_without_calling_sod():
    port = FakePort()
    service = _service(port=port, mapping={})
    with pytest.raises(AgentBuilderProjectNotBoundError):
        service.build_context(PROJECT_ID, _actor())
    with pytest.raises(AgentBuilderProjectNotBoundError):
        await service.create_run(PROJECT_ID, _actor(), _run_request(), "key-1")
    assert port.calls == []


@pytest.mark.asyncio
async def test_create_run_server_side_context_and_idempotency_key():
    port = FakePort()
    service = _service(port=port)
    result = await service.create_run(
        PROJECT_ID, _actor(), _run_request(input={"query": "q"}), "idem-42"
    )
    assert port.calls == [("create_run", "idem-42")]
    body = port.last_request.to_dict()
    assert body["graph_version"] == 3
    assert body["input"] == {"query": "q"}
    assert body["context"] == {
        "source": "gip",
        "project_external_id": EXTERNAL_ID,
        "actor_external_id": "22222222-2222-2222-2222-222222222222",
        "on_behalf_of": "ivan@example.com",
    }
    assert result.http_status == 201


@pytest.mark.asyncio
async def test_create_run_graph_pair_sends_numeric_selector():
    """Селектор `graph + version`: в СОД уходят целые числа (требование К7)."""
    port = FakePort()
    service = _service(port=port)
    dto = AgentBuilderRunCreateRequest.model_validate(
        {"graph": "9", "version": "2", "input": {"query": "q"}}
    )
    assert dto.graph == 9 and type(dto.graph) is int
    assert dto.version == 2 and type(dto.version) is int
    await service.create_run(PROJECT_ID, _actor(), dto, "idem-43")
    body = port.last_request.to_dict()
    assert body["graph"] == 9 and type(body["graph"]) is int
    assert body["version"] == 2 and type(body["version"]) is int
    assert "graph_version" not in body
    assert body["context"] == {
        "source": "gip",
        "project_external_id": EXTERNAL_ID,
        "actor_external_id": "22222222-2222-2222-2222-222222222222",
        "on_behalf_of": "ivan@example.com",
    }


@pytest.mark.parametrize("bad_graph", ["g-1", 0, -1, True])
def test_run_request_rejects_non_numeric_or_non_positive_graph(bad_graph):
    with pytest.raises(ValidationError):
        AgentBuilderRunCreateRequest.model_validate(
            {"graph": bad_graph, "version": 2}
        )


@pytest.mark.parametrize(
    "extra",
    [
        {"context": {"project_external_id": "other", "source": "gip"}},
        {"project_external_id": "other"},
        {"actor_external_id": "other"},
        {"project_id": str(uuid4())},
        {"source": "sod"},
    ],
)
def test_body_cannot_override_project_actor_or_context(extra):
    with pytest.raises(ValidationError):
        AgentBuilderRunCreateRequest(graph_version=1, **extra)


def test_body_cannot_override_resume_actor():
    with pytest.raises(ValidationError):
        AgentBuilderResumeRequest(decision="approve", actor_external_id="other")


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"graph_version": 1, "graph": 7, "version": 2},
        {"graph": 7},
        {"version": 2},
    ],
)
def test_run_request_requires_exactly_one_graph_ref(fields):
    with pytest.raises(ValidationError):
        AgentBuilderRunCreateRequest(**fields)


@pytest.mark.asyncio
async def test_resume_and_cancel_send_initiator():
    port = FakePort()
    service = _service(port=port)
    decision = AgentBuilderResumeRequest(
        decision="edit", data={"query": "y"}, comment="уточнил"
    )
    await service.resume_run(PROJECT_ID, "7", _actor(), decision)
    assert port.last_resume_payload == {
        "decision": "edit",
        "data": {"query": "y"},
        "comment": "уточнил",
        "actor_external_id": "22222222-2222-2222-2222-222222222222",
        "on_behalf_of": "ivan@example.com",
    }
    await service.cancel_run(PROJECT_ID, "7", _actor())
    cancel_call = [c for c in port.calls if c[0] == "cancel_run"][0]
    assert cancel_call[2] == {
        "actor_external_id": "22222222-2222-2222-2222-222222222222",
        "on_behalf_of": "ivan@example.com",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["get", "events", "trace", "cancel", "resume"])
async def test_foreign_run_is_404_without_proxy(action):
    port = FakePort(
        run={"id": "7", "status": "queued", "context": {"project_external_id": "other"}}
    )
    service = _service(port=port)
    with pytest.raises(AgentBuilderNotFoundError):
        if action == "get":
            await service.get_run(PROJECT_ID, "7")
        elif action == "events":
            await service.list_run_events(PROJECT_ID, "7", 0)
        elif action == "trace":
            await service.get_run_trace(PROJECT_ID, "7")
        elif action == "cancel":
            await service.cancel_run(PROJECT_ID, "7", _actor())
        else:
            await service.resume_run(
                PROJECT_ID, "7", _actor(), AgentBuilderResumeRequest(decision="approve")
            )
    assert [c[0] for c in port.calls] == ["get_run"]


@pytest.mark.asyncio
async def test_get_run_events_trace_for_own_run():
    port = FakePort()
    service = _service(port=port)
    events = await service.list_run_events(PROJECT_ID, "7", 5)
    assert events.events == [{"seq": 1}]
    trace = await service.get_run_trace(PROJECT_ID, "7")
    assert trace.run_id == "7"
    assert ("list_run_events", "7", 5) in port.calls
    assert ("get_run_trace", "7") in port.calls


@pytest.mark.asyncio
async def test_list_runs_filters_by_project_context():
    port = FakePort(
        runs=[
            {"id": "1", "context": {"project_external_id": EXTERNAL_ID}},
            {"id": "2", "context": {"project_external_id": "other"}},
            {"id": "3"},
        ]
    )
    service = _service(port=port)
    result = await service.list_runs(PROJECT_ID, status="queued", graph="g-1")
    assert [r["id"] for r in result.runs] == ["1"]
    assert result.count == 1
    assert result.raw["schema_version"] == "agent-builder-v1"
    assert ("list_runs", "queued", "g-1") in port.calls


@pytest.mark.asyncio
async def test_graphs_available_without_project_binding():
    port = FakePort()
    service = _service(port=port, mapping={})
    assert (await service.list_graphs()).count == 0
    assert ("list_graphs",) in port.calls


@pytest.mark.asyncio
async def test_disabled_service_raises_disabled():
    service = AgentBuilderService(port=None, project_map={str(PROJECT_ID): EXTERNAL_ID})
    assert service.enabled is False
    with pytest.raises(AgentBuilderDisabledError):
        await service.list_graphs()
    with pytest.raises(AgentBuilderDisabledError):
        await service.create_run(PROJECT_ID, _actor(), _run_request(), "k")
