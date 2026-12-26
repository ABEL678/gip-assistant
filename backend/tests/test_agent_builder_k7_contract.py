"""Контракт К7 «Конструктор агентов»: общие фикстуры (волна 2.6, задача 7.1).

Те же файлы и тот же ``manifest.json`` (SHA-256), что в СОД
(``agent_builder/contracts/k7/``). Здесь DTO, адаптер и httpx-клиент GIP
разбирают эти фикстуры: форма запросов/ответов, ``schema_version``
``agent-builder-v1``, коды ошибок. Негативная самопроверка: намеренное
изменение поля в фикстуре (в памяти, файлы не меняются) ломает контрактную
проверку GIP.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.application.dto.agent_builder import (
    AgentBuilderEventsResponse,
    AgentBuilderGraphListResponse,
    AgentBuilderGraphResponse,
    AgentBuilderResumeRequest,
    AgentBuilderRunCreateRequest,
    AgentBuilderRunListResponse,
    AgentBuilderRunResponse,
    AgentBuilderTemplateListResponse,
    AgentBuilderValidateResponse,
)
from backend.src.domain.ports.agent_builder_port import (
    SCOPE_READ,
    SCOPE_RESUME,
    SCOPE_RUN,
    SCOPE_WRITE,
    AgentBuilderAuthError,
    AgentBuilderConflictError,
    AgentBuilderForbiddenError,
    AgentBuilderNotFoundError,
    AgentBuilderResumeDecision,
    AgentBuilderRunContext,
    AgentBuilderRunRequest,
    AgentBuilderValidationError,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "k7"
SCHEMA_VERSION = "agent-builder-v1"
BASE = "https://sod.example.ru/api/v1"
TOKEN = "sod-contract-test-token"
SCOPES = {SCOPE_READ, SCOPE_WRITE, SCOPE_RUN, SCOPE_RESUME}


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fixture_sha256(path: Path) -> str:
    """SHA-256 содержимого с нормализацией переводов строк (LF), чтобы
    autocrlf-выкладка на Windows не ломала сверку с manifest.json."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def skeleton(value):
    """Рекурсивная форма JSON: ключи/порядок элементов и типы значений."""
    if isinstance(value, dict):
        return {key: skeleton(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [skeleton(item) for item in value]
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "null"
    return type(value).__name__


def assert_contract_shape(payload: dict, fixture: dict, name: str = "") -> None:
    """Форма ответа СОД обязана совпадать с общей фикстурой (иначе — падение)."""
    assert skeleton(payload) == skeleton(fixture), (
        f"Форма ответа К7 разошлась с фикстурой {name or '<fixture>'}"
    )
    if "schema_version" in fixture:
        assert payload["schema_version"] == SCHEMA_VERSION


def assert_schema_version(payload: dict) -> None:
    assert payload.get("schema_version") == SCHEMA_VERSION


async def _noop(_: float) -> None:
    return None


def _client(handler) -> AgentBuilderClient:
    return AgentBuilderClient(
        base_url=BASE,
        api_token=TOKEN,
        scopes=SCOPES,
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=_noop,
    )


def _json(status: int, payload: dict) -> httpx.Response:
    return httpx.Response(status, json=payload)


# ── реестр фикстур ──────────────────────────────────────────────────────────
def test_manifest_hashes_match_files():
    manifest = load_fixture("manifest.json")
    assert manifest["schema_version"] == SCHEMA_VERSION
    listed = manifest["files"]
    actual = {path.name for path in FIXTURES.glob("*.json")} - {"manifest.json"}
    assert set(listed) == actual
    for name, digest in listed.items():
        assert fixture_sha256(FIXTURES / name) == digest, name


def test_success_fixtures_carry_schema_version():
    for name in (
        "graph_list.response.json",
        "graph_detail.response.json",
        "validate.response.json",
        "validate_invalid.response.json",
        "run_create.response.json",
        "run_detail.response.json",
        "run_list.response.json",
        "events.response.json",
        "resume.response.json",
        "templates.response.json",
    ):
        assert_schema_version(load_fixture(name))


# ── шаблоны К7: волна 2 СОД ────────────────────────────────────────────────
# Новый ответ GET templates/: count=27 (3 builtin + 24 institute:<position_code>
# с metadata). Форма конверта прежняя; institute-карточки несут graph_json
# должности (start → llm → end). Старый ответ (3 builtin без metadata) — валиден.
INSTITUTE_METADATA_KEYS = {
    "position_code",
    "title",
    "origin",
    "functions",
    "disciplines",
    "stages",
    "catalog_url",
}


def test_templates_fixture_has_builtin_and_institute_positions():
    fixture = load_fixture("templates.response.json")
    templates = fixture["templates"]
    assert fixture["count"] == len(templates) == 27
    ids = [template["id"] for template in templates]
    assert len(set(ids)) == len(ids)
    builtins = [t for t in templates if t["id"].startswith("builtin:")]
    institutes = [t for t in templates if t["id"].startswith("institute:")]
    assert len(builtins) == 3
    assert len(institutes) == 24
    assert len(builtins) + len(institutes) == len(templates)

    for template in builtins:
        assert template["builtin"] is True
        assert "metadata" not in template
        assert template["mode"] in {"agent", "workflow"}
        assert isinstance(template["graph_json"], dict) and template["graph_json"]["nodes"]

    for template in institutes:
        assert template["builtin"] is True
        assert template["mode"] == "workflow"
        metadata = template["metadata"]
        assert INSTITUTE_METADATA_KEYS <= set(metadata)
        assert template["id"] == f"institute:{metadata['position_code']}"
        assert metadata["title"] and metadata["title"] in template["name"]
        assert isinstance(metadata["functions"], list)
        assert isinstance(metadata["disciplines"], list)
        assert isinstance(metadata["stages"], list)
        assert metadata["origin"]
        assert metadata["catalog_url"].startswith("/institute/")
        graph = template["graph_json"]
        assert graph["mode"] == "workflow"
        assert [node["type"] for node in graph["nodes"]] == ["start", "llm", "end"]
        llm = graph["nodes"][1]
        assert llm["data"]["model"] == "GigaChat-4-708B-A41"
        assert metadata["title"] in llm["data"]["system_prompt"]
        assert len(graph["edges"]) == 2


def test_templates_dto_accepts_new_27_and_legacy_3():
    fixture = load_fixture("templates.response.json")
    new = AgentBuilderTemplateListResponse.model_validate(fixture)
    assert new.schema_version == SCHEMA_VERSION
    assert new.count == 27 and len(new.templates) == 27
    institute = [t for t in new.templates if t["id"].startswith("institute:")]
    assert len(institute) == 24
    sample = institute[0]
    assert sample["metadata"]["position_code"] and sample["metadata"]["catalog_url"]
    # metadata и graph_json не теряются и не переписываются DTO BFF.
    assert new.model_dump()["templates"] == fixture["templates"]

    legacy_payload = {
        "schema_version": SCHEMA_VERSION,
        "templates": [t for t in fixture["templates"] if t["id"].startswith("builtin:")],
        "count": 3,
    }
    legacy = AgentBuilderTemplateListResponse.model_validate(legacy_payload)
    assert legacy.count == 3 and len(legacy.templates) == 3
    assert all("metadata" not in t for t in legacy.templates)
    assert [t["id"] for t in legacy.templates] == [
        t["id"] for t in new.templates if t["id"].startswith("builtin:")
    ]

    # Неизвестный id и лишние ключи не ломают разбор.
    extended = {
        "schema_version": SCHEMA_VERSION,
        "templates": [{"id": "future:x", "name": "X", "graph_json": {}, "extra": 1}],
        "count": 1,
        "unknown_envelope_key": True,
    }
    parsed = AgentBuilderTemplateListResponse.model_validate(extended)
    assert parsed.templates[0]["id"] == "future:x" and parsed.count == 1


# ── запросы: DTO GIP собирают ровно то, что ждёт СОД ────────────────────────
def test_run_request_dto_matches_fixture():
    fixture = load_fixture("run_create.request.json")
    context = AgentBuilderRunContext(**fixture["context"])
    request = AgentBuilderRunRequest(
        graph_version=fixture["graph_version"],
        input=fixture["input"],
        context=context,
    )
    assert request.to_dict() == fixture
    assert_contract_shape(request.to_dict(), fixture, "run_create.request.json")

    dto = AgentBuilderRunCreateRequest.model_validate(
        {key: fixture[key] for key in ("graph_version", "input")}
    )
    assert dto.graph_version == fixture["graph_version"]
    assert dto.input == fixture["input"]
    assert dto.graph is None and dto.version is None


def test_run_request_both_selectors_carry_sod_k7_integer_types():
    """Оба варианта селектора К7, которые строит GIP, проходят требования СОД.

    SOD К7 (`external_api/k7_serializers.py::parse_run_create`) принимает
    только ``int``: ``graph_version`` — целое, либо пара ``graph`` + ``version``
    — целые (как ``IntegerField`` внутреннего API). Строка ``"9"`` → 422
    ``invalid_field``. Здесь тело, собранное DTO BFF и портом, проверяется на
    те же типы/форму, что и общая фикстура ``run_create.request.json``.
    """
    fixture = load_fixture("run_create.request.json")
    context = AgentBuilderRunContext(**fixture["context"])

    # вариант 1: graph_version (общая фикстура СОД) — целое
    by_version = AgentBuilderRunCreateRequest.model_validate(
        {"graph_version": fixture["graph_version"], "input": fixture["input"]}
    )
    body_version = AgentBuilderRunRequest(
        graph_version=by_version.graph_version,
        input=by_version.input,
        context=context,
    ).to_dict()
    assert body_version == fixture
    assert type(body_version["graph_version"]) is int

    # вариант 2: пара graph + version — оба целые
    by_graph = AgentBuilderRunCreateRequest.model_validate(
        {"graph": 7, "version": fixture["graph_version"], "input": fixture["input"]}
    )
    assert by_graph.graph == 7 and type(by_graph.graph) is int
    assert type(by_graph.version) is int
    assert by_graph.graph_version is None
    body_graph = AgentBuilderRunRequest(
        graph=by_graph.graph,
        version=by_graph.version,
        input=by_graph.input,
        context=context,
    ).to_dict()
    assert body_graph == {
        "graph": 7,
        "version": fixture["graph_version"],
        "input": fixture["input"],
        "context": fixture["context"],
    }
    assert type(body_graph["graph"]) is int
    assert type(body_graph["version"]) is int
    assert "graph_version" not in body_graph

    # форма — как у фикстуры СОД, только селектор заменён на graph + version
    expected_shape = skeleton(fixture)
    expected_shape.pop("graph_version")
    expected_shape["graph"] = "int"
    expected_shape["version"] = "int"
    assert skeleton(body_graph) == expected_shape

    # после JSON-сериализации по проводу типы не меняются (не "7"/"5")
    wire = json.loads(json.dumps(body_graph))
    assert wire == body_graph
    assert type(wire["graph"]) is int and type(wire["version"]) is int

    # устаревший клиент со строкой: DTO приводит к int до отправки в СОД
    legacy = AgentBuilderRunCreateRequest.model_validate(
        {"graph": "9", "version": "2", "input": {}}
    )
    assert legacy.graph == 9 and type(legacy.graph) is int
    assert legacy.version == 2 and type(legacy.version) is int
    legacy_body = AgentBuilderRunRequest(
        graph=legacy.graph, version=legacy.version, input=legacy.input
    ).to_dict()
    assert legacy_body == {"graph": 9, "version": 2, "input": {}}
    assert type(legacy_body["graph"]) is int and type(legacy_body["version"]) is int

    # нечисловая строка отвергается DTO (422 BFF), в СОД не уходит
    with pytest.raises(ValidationError):
        AgentBuilderRunCreateRequest.model_validate({"graph": "g-1", "version": 2})


def test_resume_request_dto_matches_fixture():
    fixture = load_fixture("resume.request.json")
    dto = AgentBuilderResumeRequest.model_validate(
        {"decision": fixture["decision"], "comment": fixture["comment"]}
    )
    decision = AgentBuilderResumeDecision(decision=dto.decision, comment=dto.comment)
    payload = decision.to_dict()
    payload.update(
        {
            "actor_external_id": fixture["actor_external_id"],
            "on_behalf_of": fixture["on_behalf_of"],
        }
    )
    assert payload == fixture


# ── ответы: DTO BFF принимают фикстуры ──────────────────────────────────────
def test_response_dtos_validate_fixtures():
    graph_list = AgentBuilderGraphListResponse.model_validate(
        load_fixture("graph_list.response.json")
    )
    assert graph_list.schema_version == SCHEMA_VERSION
    assert graph_list.count == 1 and len(graph_list.graphs) == 1
    assert isinstance(graph_list.graphs[0]["id"], int)

    graph = AgentBuilderGraphResponse.model_validate(
        load_fixture("graph_detail.response.json")
    )
    assert graph.graph["version"] == 1
    assert isinstance(graph.graph["graph_json"], dict)

    valid = AgentBuilderValidateResponse.model_validate(
        load_fixture("validate.response.json")
    )
    assert valid.valid is True and valid.errors == [] and valid.warnings == []

    invalid = AgentBuilderValidateResponse.model_validate(
        load_fixture("validate_invalid.response.json")
    )
    assert invalid.valid is False and len(invalid.errors) == 1

    for name in (
        "run_create.response.json",
        "run_detail.response.json",
        "resume.response.json",
    ):
        run = AgentBuilderRunResponse.model_validate(load_fixture(name))
        assert isinstance(run.run["id"], int)
        assert run.run["context"]["source"] == "gip"

    run_list = AgentBuilderRunListResponse.model_validate(
        load_fixture("run_list.response.json")
    )
    assert run_list.count == 1 and len(run_list.runs) == 1

    events = AgentBuilderEventsResponse.model_validate(
        load_fixture("events.response.json")
    )
    assert events.status == "paused_human"
    assert events.is_terminal is False
    assert events.next_after_seq == 1
    assert events.events[0]["type"] == "human.requested"


# ── адаптер (httpx-клиент) разбирает те же фикстуры ─────────────────────────
@pytest.mark.asyncio
async def test_client_parses_success_fixtures_and_sends_contract_requests():
    fixtures = {
        "graph_list": load_fixture("graph_list.response.json"),
        "graph_detail": load_fixture("graph_detail.response.json"),
        "validate": load_fixture("validate.response.json"),
        "run_create": load_fixture("run_create.response.json"),
        "run_list": load_fixture("run_list.response.json"),
        "run_detail": load_fixture("run_detail.response.json"),
        "events": load_fixture("events.response.json"),
        "resume": load_fixture("resume.response.json"),
        "templates": load_fixture("templates.response.json"),
    }
    run_request = load_fixture("run_create.request.json")
    resume_request = load_fixture("resume.request.json")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/api/v1/agent-builder/graphs/":
            return _json(200, fixtures["graph_list"])
        if path == "/api/v1/agent-builder/graphs/7/":
            return _json(200, fixtures["graph_detail"])
        if path == "/api/v1/agent-builder/templates/":
            return _json(200, fixtures["templates"])
        if path == "/api/v1/agent-builder/validate/":
            return _json(200, fixtures["validate"])
        if path == "/api/v1/agent-builder/runs/" and request.method == "POST":
            return _json(201, fixtures["run_create"])
        if path == "/api/v1/agent-builder/runs/":
            return _json(200, fixtures["run_list"])
        if path == "/api/v1/agent-builder/runs/1/":
            return _json(200, fixtures["run_detail"])
        if path == "/api/v1/agent-builder/runs/1/events/":
            return _json(200, fixtures["events"])
        if path == "/api/v1/agent-builder/runs/1/resume/":
            return _json(200, fixtures["resume"])
        raise AssertionError(f"неожиданный запрос {request.method} {path}")

    client = _client(handler)

    graph_list = await client.list_graphs()
    assert_contract_shape(graph_list.to_dict(), fixtures["graph_list"], "graph_list")
    assert graph_list.count == 1 and graph_list.graphs[0]["name"] == "Граф A"

    graph = await client.get_graph("7")
    assert_contract_shape(graph.to_dict(), fixtures["graph_detail"], "graph_detail")
    assert graph.graph["version"] == 1
    assert graph.graph["graph_json"]["nodes"]

    listed = await client.list_templates()
    assert_contract_shape(listed.to_dict(), fixtures["templates"], "templates")
    assert listed.count == 27 and len(listed.templates) == 27
    assert listed.to_dict() == fixtures["templates"]
    institute = [t for t in listed.templates if t["id"].startswith("institute:")]
    assert len(institute) == 24
    assert institute[0]["metadata"]["position_code"] in institute[0]["id"]
    assert institute[0]["graph_json"]["nodes"][1]["data"]["model"] == "GigaChat-4-708B-A41"

    validation = await client.validate_graph({"graph_json": graph.graph["graph_json"]})
    assert_contract_shape(
        validation.to_dict(), fixtures["validate"], "validate"
    )
    assert validation.valid is True

    created = await client.create_run(
        AgentBuilderRunRequest(
            graph_version=run_request["graph_version"],
            input=run_request["input"],
            context=AgentBuilderRunContext(**run_request["context"]),
        ),
        "k7-contract-key",
    )
    assert_contract_shape(created.to_dict(), fixtures["run_create"], "run_create")
    assert created.run_id == 1

    runs = await client.list_runs()
    assert_contract_shape(runs.to_dict(), fixtures["run_list"], "run_list")
    assert runs.count == 1

    detail = await client.get_run("1")
    assert_contract_shape(detail.to_dict(), fixtures["run_detail"], "run_detail")

    page = await client.list_run_events("1", after_seq=0)
    assert_contract_shape(page.to_dict(), fixtures["events"], "events")
    assert page.next_after_seq == 1 and page.is_terminal is False
    assert page.events[0]["type"] == "human.requested"

    resumed = await client.resume_run("1", resume_request)
    assert_contract_shape(resumed.to_dict(), fixtures["resume"], "resume")
    assert resumed.run["id"] == 2

    # исходящие запросы GIP → СОД: пути К7, Bearer, тело запуска и HITL
    run_call = next(
        r for r in seen
        if r.method == "POST" and r.url.path == "/api/v1/agent-builder/runs/"
    )
    assert json.loads(run_call.content) == run_request
    assert run_call.headers["idempotency-key"] == "k7-contract-key"
    resume_call = next(
        r for r in seen if r.url.path == "/api/v1/agent-builder/runs/1/resume/"
    )
    assert json.loads(resume_call.content) == resume_request
    events_call = next(r for r in seen if r.url.path.endswith("/events/"))
    assert events_call.url.params["after_seq"] == "0"
    assert all(r.headers["authorization"] == f"Bearer {TOKEN}" for r in seen)
    assert all(r.url.path.startswith("/api/v1/agent-builder/") for r in seen)


# ── коды ошибок: фикстуры → типизированные исключения порта ─────────────────
ERROR_CASES = [
    (
        "error_401_unauthorized.response.json",
        401,
        AgentBuilderAuthError,
        "unauthorized",
        None,
    ),
    (
        "error_403_forbidden.response.json",
        403,
        AgentBuilderForbiddenError,
        "forbidden",
        None,
    ),
    (
        "error_404_graph_not_found.response.json",
        404,
        AgentBuilderNotFoundError,
        "graph_not_found",
        None,
    ),
    (
        "error_409_idempotency_conflict.response.json",
        409,
        AgentBuilderConflictError,
        "idempotency_conflict",
        "idempotency_conflict",
    ),
    (
        "error_409_state_conflict.response.json",
        409,
        AgentBuilderConflictError,
        "state_conflict",
        "run_not_paused",
    ),
    (
        "error_422_validation_error.response.json",
        422,
        AgentBuilderValidationError,
        "validation_error",
        "graph_version_required",
    ),
    (
        "error_422_invalid_graph.response.json",
        422,
        AgentBuilderValidationError,
        "invalid_graph",
        "invalid_graph",
    ),
    (
        "error_422_invalid_human_decision.response.json",
        422,
        AgentBuilderValidationError,
        "validation_error",
        "invalid_human_decision",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "status", "error_cls", "code", "reason"), ERROR_CASES
)
async def test_client_maps_error_fixtures(name, status, error_cls, code, reason):
    fixture = load_fixture(name)
    with pytest.raises(error_cls) as exc:
        await _client(lambda r: _json(status, fixture)).list_graphs()
    err = exc.value
    assert err.code == code
    assert err.http_status == status
    if reason is not None:
        assert err.reason == reason
    if "details" in fixture:
        assert err.details == fixture["details"]
    if name == "error_422_invalid_graph.response.json":
        assert isinstance(err.issues, list) and err.issues[0]["code"] == "invalid_graph"


# ── негативная самопроверка: мутация поля в памяти ломает контракт GIP ──────
def test_mutating_fixture_field_breaks_gip_contract_check():
    fixture = load_fixture("graph_list.response.json")
    assert_contract_shape(json.loads(json.dumps(fixture)), fixture, "graph_list")

    renamed = json.loads(json.dumps(fixture))
    renamed["items"] = renamed.pop("graphs")
    with pytest.raises(AssertionError):
        assert_contract_shape(renamed, fixture, "graph_list")

    changed_version = json.loads(json.dumps(fixture))
    changed_version["schema_version"] = "agent-builder-v2"
    with pytest.raises(AssertionError):
        assert_contract_shape(changed_version, fixture, "graph_list")

    # DTO/адаптер тоже замечает подмену: графов нет, count не сходится
    mutated_dto = AgentBuilderGraphListResponse.model_validate(renamed)
    assert mutated_dto.graphs == []
    assert len(mutated_dto.graphs) != fixture["count"]


def test_mutating_event_field_breaks_contract_check():
    fixture = load_fixture("events.response.json")
    mutated = json.loads(json.dumps(fixture))
    mutated["events"][0]["type"] = "human.requested.v2"
    mutated["events"][0].pop("payload")
    with pytest.raises(AssertionError):
        assert_contract_shape(mutated, fixture, "events")
