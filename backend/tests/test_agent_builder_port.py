"""Unit-тесты порта К7 (3.1): сериализация DTO и чистота домена."""

from __future__ import annotations

import ast
from pathlib import Path

from backend.src.domain.ports.agent_builder_port import (
    AGENT_BUILDER_SCHEMA_VERSION,
    AGENT_BUILDER_SCOPES,
    AgentBuilderEventPage,
    AgentBuilderGraph,
    AgentBuilderGraphList,
    AgentBuilderResumeDecision,
    AgentBuilderRun,
    AgentBuilderRunContext,
    AgentBuilderRunList,
    AgentBuilderRunRequest,
    AgentBuilderTemplateList,
    AgentBuilderTrace,
    AgentBuilderValidationResult,
)

DOMAIN_FILE = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "domain"
    / "ports"
    / "agent_builder_port.py"
)
FORBIDDEN = {"fastapi", "sqlalchemy", "pydantic", "httpx", "starlette"}


def test_constants_match_k7_contract():
    assert AGENT_BUILDER_SCHEMA_VERSION == "agent-builder-v1"
    assert set(AGENT_BUILDER_SCOPES) == {
        "agent:read",
        "agent:write",
        "agent:run",
        "agent:resume",
    }


def test_run_context_serialization():
    ctx = AgentBuilderRunContext(
        project_external_id="gip-project-uuid",
        actor_external_id="user-uuid",
        on_behalf_of="ivan@example.com",
    )
    assert ctx.to_dict() == {
        "source": "gip",
        "project_external_id": "gip-project-uuid",
        "actor_external_id": "user-uuid",
        "on_behalf_of": "ivan@example.com",
    }


def test_run_request_by_graph_version():
    ctx = AgentBuilderRunContext("p-1", "u-1", "u@example.com")
    body = AgentBuilderRunRequest(
        graph_version=12, input={"query": "x"}, context=ctx
    ).to_dict()
    assert body == {
        "graph_version": 12,
        "input": {"query": "x"},
        "context": ctx.to_dict(),
    }


def test_run_request_by_graph_and_version():
    body = AgentBuilderRunRequest(graph=7, version=3).to_dict()
    assert body == {"graph": 7, "version": 3, "input": {}}
    assert type(body["graph"]) is int and type(body["version"]) is int


def test_run_request_by_graph_and_version_coerces_legacy_strings():
    body = AgentBuilderRunRequest(graph="7", version=3).to_dict()
    assert body == {"graph": 7, "version": 3, "input": {}}
    assert type(body["graph"]) is int


def test_resume_decision_serialization():
    assert AgentBuilderResumeDecision("approve").to_dict() == {
        "decision": "approve"
    }
    assert AgentBuilderResumeDecision(
        "edit", data={"query": "y"}, comment="ок"
    ).to_dict() == {
        "decision": "edit",
        "data": {"query": "y"},
        "comment": "ок",
    }


def test_graph_list_from_payload_keeps_raw_and_status():
    raw = {
        "schema_version": "agent-builder-v1",
        "graphs": [{"id": 1, "name": "A"}],
        "count": 1,
    }
    dto = AgentBuilderGraphList.from_payload(raw, http_status=200)
    assert dto.graphs == [{"id": 1, "name": "A"}]
    assert dto.count == 1
    assert dto.http_status == 200
    assert dto.to_dict() == raw


def test_graph_from_payload_and_version():
    raw = {
        "schema_version": "agent-builder-v1",
        "graph": {"id": 5, "name": "Граф"},
        "version": 2,
    }
    dto = AgentBuilderGraph.from_payload(raw, http_status=201)
    assert dto.graph["id"] == 5
    assert dto.version == 2
    assert dto.http_status == 201
    assert dto.to_dict()["schema_version"] == "agent-builder-v1"


def test_template_list_from_payload():
    dto = AgentBuilderTemplateList.from_payload(
        {"templates": [{"id": "builtin:x"}], "count": 1}
    )
    assert [t["id"] for t in dto.templates] == ["builtin:x"]
    assert dto.count == 1


def test_template_list_from_payload_keeps_institute_metadata_and_legacy_list():
    institute = {
        "id": "institute:rail-engineer",
        "name": "Агент должности: Инженер железнодорожных путей",
        "description": "Шаблон должности",
        "mode": "workflow",
        "builtin": True,
        "graph_json": {"schema_version": 1, "nodes": [], "edges": []},
        "metadata": {
            "position_code": "rail-engineer",
            "title": "Инженер железнодорожных путей",
            "origin": "matrix-v2",
            "functions": ["Разработка"],
            "disciplines": ["ПЖ"],
            "stages": ["ПД"],
            "catalog_url": "/institute/agents/rail-engineer/",
        },
    }
    payload = {
        "schema_version": "agent-builder-v1",
        "templates": [{"id": "builtin:qa", "name": "QA-агент", "graph_json": {}}, institute],
        "count": 2,
    }
    dto = AgentBuilderTemplateList.from_payload(payload)
    assert dto.count == 2
    assert [t["id"] for t in dto.templates] == ["builtin:qa", "institute:rail-engineer"]
    assert dto.templates[1]["metadata"]["position_code"] == "rail-engineer"
    assert dto.to_dict() == payload

    legacy = AgentBuilderTemplateList.from_payload(
        {"schema_version": "agent-builder-v1", "templates": [{"id": "builtin:x"}], "count": 3}
    )
    assert legacy.count == 3 and len(legacy.templates) == 1
    assert AgentBuilderTemplateList.from_payload({"templates": []}).count == 0


def test_validation_result_from_payload():
    dto = AgentBuilderValidationResult.from_payload(
        {
            "valid": False,
            "errors": [{"code": "node_missing"}],
            "warnings": ["w"],
        }
    )
    assert dto.valid is False
    assert dto.errors == [{"code": "node_missing"}]
    assert dto.warnings == ["w"]


def test_run_and_run_list_from_payload():
    run_dto = AgentBuilderRun.from_payload({"run": {"id": 7, "status": "queued"}})
    assert run_dto.run["id"] == 7
    assert run_dto.run_id == 7
    list_dto = AgentBuilderRunList.from_payload(
        {"runs": [{"id": 7}, {"id": 8}], "count": 2}
    )
    assert list_dto.count == 2
    assert len(list_dto.runs) == 2


def test_event_page_from_payload():
    dto = AgentBuilderEventPage.from_payload(
        {
            "run_id": 7,
            "status": "running",
            "is_terminal": False,
            "events": [{"seq": 1}, {"seq": 2}],
            "next_after_seq": 2,
            "has_more": True,
        }
    )
    assert dto.run_id == 7
    assert dto.status == "running"
    assert dto.is_terminal is False
    assert dto.events == [{"seq": 1}, {"seq": 2}]
    assert dto.next_after_seq == 2
    assert dto.has_more is True


def test_trace_from_payload():
    raw = {"run_id": 7, "spans": [], "events": [], "schema_version": "agent-builder-v1"}
    dto = AgentBuilderTrace.from_payload(raw)
    assert dto.run_id == 7
    assert dto.to_dict() == raw


def test_domain_port_imports_only_stdlib():
    tree = ast.parse(DOMAIN_FILE.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported & FORBIDDEN == set()
    assert imported <= {"__future__", "abc", "dataclasses", "typing"}
