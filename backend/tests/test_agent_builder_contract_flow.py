"""Контрактный сценарий «GIP BFF → мок СОД» К7 (волна 2.6, задача 7.2).

Полный путь без сети, реального СОД и LLM: реальные BFF-роуты GIP и
`AgentBuilderService` поверх настоящего httpx-клиента `AgentBuilderClient`
с `httpx.MockTransport` вместо СОД. Сценарий: список графов → запуск с
контекстом → опрос событий `after_seq` → HITL-одобрение → `succeeded`.
Проверяется, что в исходящих запросах GIP → СОД есть `actor_external_id` и
`context` (source='gip', project_external_id, on_behalf_of), курсор
`after_seq` растёт, а фронтенд GIP не обращается к СОД напрямую.
"""
from __future__ import annotations

import copy
import json
import re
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
from backend.src.application.use_cases.agent_builder_service import (
    AgentBuilderService,
)
from backend.src.domain.ports.agent_builder_port import (
    SCOPE_READ,
    SCOPE_RESUME,
    SCOPE_RUN,
    SCOPE_WRITE,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import (
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "k7"
SCHEMA_VERSION = "agent-builder-v1"
BASE_URL = "https://sod.internal.example/api/v1"
TOKEN = "sod-contract-flow-canary-token"
SCOPES = {SCOPE_READ, SCOPE_WRITE, SCOPE_RUN, SCOPE_RESUME}
API_PREFIX = "/api/v1/agent-builder"
PROJECT_ID = uuid4()
EXTERNAL_ID = "gip-project-a"
ON_BEHALF_OF = "ivan@example.com"
IDEMPOTENCY_KEY = "gip-flow-idem-1"
REPO = Path(__file__).resolve().parents[2]
FRONTEND_SRC = REPO / "frontend" / "src"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


async def _noop(_: float) -> None:
    return None


def _run(fixtures: dict, status: str, context: dict) -> dict:
    """Запуск из фикстуры с нужным статусом (форма/поля — как у СОД)."""
    run = copy.deepcopy(fixtures["run_create"]["run"])
    run["status"] = status
    run["context"] = dict(context)
    if status != "queued":
        run["started_at"] = "2026-01-15T10:00:05Z"
        run["created_at"] = "2026-01-15T10:00:00Z"
    if status == "succeeded":
        run["finished_at"] = "2026-01-15T10:00:09Z"
        run["output"] = {"answer": "Готово"}
    return run


class MockSod:
    """Фейковый upstream СОД К7 на httpx.MockTransport (без сети)."""

    def __init__(self) -> None:
        self.fixtures = {
            "graph_list": load_fixture("graph_list.response.json"),
            "events": load_fixture("events.response.json"),
            "run_create": load_fixture("run_create.response.json"),
        }
        self.calls: list[dict] = []
        self.status = "queued"
        self.context: dict = {}

    def _record(self, request: httpx.Request) -> dict:
        body = json.loads(request.content) if request.content else None
        call = {
            "method": request.method,
            "path": request.url.path,
            "query": dict(request.url.params),
            "body": body,
            "authorization": request.headers.get("authorization"),
            "idempotency_key": request.headers.get("idempotency-key"),
            "host": request.url.host,
        }
        self.calls.append(call)
        return call

    def handler(self, request: httpx.Request) -> httpx.Response:
        call = self._record(request)
        path = request.url.path
        if not path.startswith(API_PREFIX + "/"):
            raise AssertionError(f"GIP ушёл мимо К7: {path}")
        sub = path[len(API_PREFIX):]
        if request.method == "GET" and sub == "/graphs/":
            return httpx.Response(200, json=self.fixtures["graph_list"])
        if request.method == "POST" and sub == "/runs/":
            self.context = dict(call["body"]["context"])
            self.status = "paused_human"
            return httpx.Response(
                201,
                json={
                    "schema_version": SCHEMA_VERSION,
                    "run": _run(self.fixtures, "queued", self.context),
                },
            )
        if request.method == "GET" and sub == "/runs/1/":
            return httpx.Response(
                200,
                json={
                    "schema_version": SCHEMA_VERSION,
                    "run": _run(self.fixtures, self.status, self.context),
                },
            )
        if request.method == "GET" and sub == "/runs/1/events/":
            if self.status == "paused_human":
                return httpx.Response(200, json=self.fixtures["events"])
            assert self.status == "succeeded"
            page = copy.deepcopy(self.fixtures["events"])
            page["run_id"] = 1
            page["status"] = "succeeded"
            page["is_terminal"] = True
            page["events"] = [
                {
                    "seq": 2,
                    "type": "run.succeeded",
                    "payload": {"answer": "Готово"},
                    "created_at": "2026-01-15T10:00:09Z",
                }
            ]
            page["next_after_seq"] = 2
            page["has_more"] = False
            return httpx.Response(200, json=page)
        if request.method == "POST" and sub == "/runs/1/resume/":
            self.status = "succeeded"
            return httpx.Response(
                200,
                json={
                    "schema_version": SCHEMA_VERSION,
                    "run": _run(self.fixtures, "succeeded", self.context),
                },
            )
        raise AssertionError(f"неожиданный запрос к моку СОД: {request.method} {path}")


def _build_app(sod: MockSod, actor):
    app = FastAPI()
    app.include_router(router)
    register_agent_builder_exception_handlers(app)
    transport = httpx.MockTransport(sod.handler)
    client = AgentBuilderClient(
        base_url=BASE_URL,
        api_token=TOKEN,
        scopes=SCOPES,
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=transport,
        sleep=_noop,
    )
    service = AgentBuilderService(
        port=client, project_map={str(PROJECT_ID): EXTERNAL_ID}
    )
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_db_session] = empty_session
    app.dependency_overrides[get_project_repo] = project_repo_stub
    app.dependency_overrides[get_project_member_repo] = (
        lambda: member_repo_stub(PROJECT_ID)
    )
    app.dependency_overrides[get_agent_builder_service] = lambda: service
    return app


async def _call(app: FastAPI, method: str, suffix: str, **kwargs):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(
            method, f"/api/agent-builder/projects/{PROJECT_ID}{suffix}", **kwargs
        )


@pytest.mark.asyncio
async def test_bff_to_mock_sod_full_scenario_graphs_run_events_hitl_succeeded():
    sod = MockSod()
    actor = make_actor(role=UserRole.GIP)
    actor.email = ON_BEHALF_OF
    app = _build_app(sod, actor)
    run_request = load_fixture("run_create.request.json")
    resume_request = load_fixture("resume.request.json")
    expected_context = {
        "source": "gip",
        "project_external_id": EXTERNAL_ID,
        "actor_external_id": str(actor.id),
        "on_behalf_of": ON_BEHALF_OF,
    }

    # 1) список графов
    graphs = await _call(app, "GET", "/graphs")
    assert graphs.status_code == 200, graphs.text
    assert graphs.json()["schema_version"] == SCHEMA_VERSION
    assert graphs.json()["count"] == 1
    assert graphs.json()["graphs"][0]["name"] == "Граф A"

    # 2) запуск: контекст и инициатор подставляет сервер GIP
    created = await _call(
        app,
        "POST",
        "/runs",
        json={"graph_version": run_request["graph_version"], "input": run_request["input"]},
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )
    assert created.status_code == 201, created.text
    created_run = created.json()["run"]
    assert created_run["id"] == 1
    assert created_run["context"] == expected_context

    # 3) опрос событий after_seq=0 → paused_human, human.requested
    first = await _call(app, "GET", "/runs/1/events", params={"after_seq": 0})
    assert first.status_code == 200, first.text
    first_page = first.json()
    assert first_page["status"] == "paused_human"
    assert first_page["is_terminal"] is False
    assert first_page["events"][0]["type"] == "human.requested"
    assert first_page["next_after_seq"] == 1
    cursor = first_page["next_after_seq"]

    # 4) HITL-одобрение (resume approve)
    resumed = await _call(
        app,
        "POST",
        "/runs/1/resume",
        json={"decision": "approve", "comment": resume_request["comment"]},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["run"]["status"] == "succeeded"

    # 5) финальный опрос с курсором after_seq → терминальный succeeded
    last = await _call(app, "GET", "/runs/1/events", params={"after_seq": cursor})
    assert last.status_code == 200, last.text
    last_page = last.json()
    assert last_page["status"] == "succeeded"
    assert last_page["is_terminal"] is True
    assert last_page["events"][-1]["type"] == "run.succeeded"
    assert last_page["next_after_seq"] == 2
    detail = await _call(app, "GET", "/runs/1")
    assert detail.status_code == 200
    assert detail.json()["run"]["status"] == "succeeded"

    # ── исходящие запросы GIP → СОД ──
    assert sod.calls, "BFF не сходил в СОД"
    assert all(call["host"] == "sod.internal.example" for call in sod.calls)
    assert all(call["path"].startswith(API_PREFIX + "/") for call in sod.calls)
    assert all(call["authorization"] == f"Bearer {TOKEN}" for call in sod.calls)

    create_calls = [
        c for c in sod.calls if c["method"] == "POST" and c["path"] == API_PREFIX + "/runs/"
    ]
    assert len(create_calls) == 1
    created_body = create_calls[0]["body"]
    assert created_body["graph_version"] == run_request["graph_version"]
    assert created_body["input"] == run_request["input"]
    assert created_body["context"] == expected_context
    assert created_body["context"]["source"] == "gip"
    assert created_body["context"]["actor_external_id"] == str(actor.id)
    assert create_calls[0]["idempotency_key"] == IDEMPOTENCY_KEY

    events_calls = [
        c for c in sod.calls if c["method"] == "GET" and c["path"].endswith("/events/")
    ]
    assert [c["query"].get("after_seq") for c in events_calls] == ["0", "1"]

    resume_calls = [
        c for c in sod.calls if c["method"] == "POST" and c["path"].endswith("/resume/")
    ]
    assert len(resume_calls) == 1
    assert resume_calls[0]["body"] == {
        "decision": "approve",
        "comment": resume_request["comment"],
        "actor_external_id": str(actor.id),
        "on_behalf_of": ON_BEHALF_OF,
    }
    # токен СОД не попал в ответы BFF
    for response in (graphs, created, first, resumed, last, detail):
        assert TOKEN not in response.text
        assert BASE_URL not in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(("graph_value", "version_value"), [(7, 2), ("7", "2")])
async def test_bff_run_with_graph_pair_sends_numeric_selector_to_sod(
    graph_value, version_value
):
    """BFF → СОД: пара graph + version уходит целыми числами (К7)."""
    sod = MockSod()
    actor = make_actor(role=UserRole.GIP)
    app = _build_app(sod, actor)
    key = f"gip-flow-idem-graph-{type(graph_value).__name__}"
    created = await _call(
        app,
        "POST",
        "/runs",
        json={
            "graph": graph_value,
            "version": version_value,
            "input": {"query": "Проверь RFI"},
        },
        headers={"Idempotency-Key": key},
    )
    assert created.status_code == 201, created.text
    create_calls = [
        c for c in sod.calls if c["method"] == "POST" and c["path"] == API_PREFIX + "/runs/"
    ]
    assert len(create_calls) == 1
    body = create_calls[0]["body"]
    assert body["graph"] == 7 and type(body["graph"]) is int
    assert body["version"] == 2 and type(body["version"]) is int
    assert "graph_version" not in body
    assert body["context"]["source"] == "gip"
    assert create_calls[0]["idempotency_key"] == key


# ── фронтенд GIP не обращается к СОД напрямую ──────────────────────────────
AGENT_FRONTEND_FILES = [
    "api/agentBuilderApi.ts",
    "lib/agentBuilderAdapter.ts",
    "lib/agentBuilderAvailability.ts",
    "lib/agentRuns.ts",
    "hooks/useAgentRuns.ts",
    "pages/AgentBuilderPage.tsx",
    "pages/AgentWorkspacePage.tsx",
]
FORBIDDEN_DIRECT = (
    "SOD_BASE_URL",
    "SOD_AGENT_BUILDER_TOKEN",
    "SOD_AGENT_BUILDER_PROJECT_MAP",
    "/api/v1/agent-builder",
    "agent-builder/v1",
)
API_CALL = re.compile(r"apiClient\.(?:get|post|put|patch|delete)(?:<[^>]*>)?\(")


def _agent_frontend_sources() -> dict[str, str]:
    files = [FRONTEND_SRC / name for name in AGENT_FRONTEND_FILES]
    files += sorted((FRONTEND_SRC / "components" / "agent-builder").glob("*.tsx"))
    return {str(path): path.read_text(encoding="utf-8") for path in files}


def test_frontend_agent_code_has_no_direct_sod_urls_or_secrets():
    sources = _agent_frontend_sources()
    assert len(sources) >= len(AGENT_FRONTEND_FILES)
    for path, text in sources.items():
        for marker in FORBIDDEN_DIRECT:
            assert marker not in text, f"{path}: прямой доступ к СОД ({marker})"


def test_frontend_agent_api_calls_only_go_to_gip_bff():
    path = FRONTEND_SRC / "api" / "agentBuilderApi.ts"
    text = path.read_text(encoding="utf-8")
    api_base = re.search(
        r"function projectBase\(projectId: string\): string \{\s*return `([^`]+)`",
        text,
    )
    assert api_base, "projectBase не найден"
    assert api_base.group(1).startswith("/agent-builder/projects/")
    assert "api/v1" not in api_base.group(1)

    lines = text.splitlines()
    calls = 0
    for index, line in enumerate(lines):
        if not API_CALL.search(line):
            continue
        calls += 1
        tail = line[API_CALL.search(line).end():].strip()
        path_expr = tail
        if not path_expr:
            path_expr = next(
                (ln.strip() for ln in lines[index + 1:] if ln.strip()), ""
            )
        allowed = (
            path_expr.startswith('"/agent-builder')
            or "projectBase(" in path_expr
            or "graphPath(" in path_expr
            or "runPath(" in path_expr
        )
        assert allowed, f"agentBuilderApi.ts:{index + 1}: путь мимо BFF: {path_expr!r}"
    assert calls >= 10, "ожидались вызовы BFF через apiClient"
    for forbidden in ("fetch(", "XMLHttpRequest", "axios", "http://", "https://"):
        assert forbidden not in text, f"прямой сетевой вызов в agentBuilderApi.ts: {forbidden}"
