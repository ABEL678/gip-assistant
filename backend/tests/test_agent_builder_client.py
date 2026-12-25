"""Тесты httpx-адаптера К7 (3.2): успех, коды ошибок, ретраи, секреты."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.domain.ports.agent_builder_port import (
    AgentBuilderAuthError,
    AgentBuilderConflictError,
    AgentBuilderDisabledError,
    AgentBuilderError,
    AgentBuilderForbiddenError,
    AgentBuilderNotFoundError,
    AgentBuilderRunContext,
    AgentBuilderRunRequest,
    AgentBuilderTimeoutError,
    AgentBuilderUnavailableError,
    AgentBuilderValidationError,
)

BASE = "https://sod.example.ru/api/v1"
TOKEN = "sod-secret-token-abc123"
SCOPES = {"agent:read", "agent:write", "agent:run", "agent:resume"}


async def _noop(_: float) -> None:
    return None


def _client(handler, **kwargs) -> AgentBuilderClient:
    options = {
        "base_url": BASE,
        "api_token": TOKEN,
        "scopes": SCOPES,
        "max_attempts": 3,
        "backoff_base_seconds": 0.0,
        "transport": httpx.MockTransport(handler),
        "sleep": _noop,
    }
    options.update(kwargs)
    return AgentBuilderClient(**options)


def _json(status: int, payload: dict) -> httpx.Response:
    return httpx.Response(status, json=payload)


def _graph_payload():
    return {
        "schema_version": "agent-builder-v1",
        "graphs": [{"id": 1, "name": "A"}],
        "count": 1,
    }


@pytest.mark.asyncio
async def test_list_graphs_success_bearer_and_path():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _json(200, _graph_payload())

    dto = await _client(handler).list_graphs()
    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/api/v1/agent-builder/graphs/"
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert dto.graphs == [{"id": 1, "name": "A"}]
    assert dto.count == 1


@pytest.mark.asyncio
async def test_401_maps_to_auth_error():
    with pytest.raises(AgentBuilderAuthError) as exc:
        await _client(
            lambda r: _json(401, {"code": "unauthorized", "error": "bad token"})
        ).list_graphs()
    assert exc.value.code == "unauthorized"
    assert exc.value.http_status == 401


@pytest.mark.asyncio
async def test_403_maps_to_forbidden():
    with pytest.raises(AgentBuilderForbiddenError) as exc:
        await _client(
            lambda r: _json(403, {"code": "forbidden", "error": "no scope"})
        ).list_templates()
    assert exc.value.code == "forbidden"


@pytest.mark.asyncio
async def test_404_maps_to_not_found_with_sod_code():
    with pytest.raises(AgentBuilderNotFoundError) as exc:
        await _client(
            lambda r: _json(404, {"code": "run_not_found", "error": "нет"})
        ).get_run("42")
    assert exc.value.code == "run_not_found"
    assert exc.value.http_status == 404


@pytest.mark.asyncio
async def test_422_invalid_graph_issues_list():
    payload = {
        "code": "invalid_graph",
        "error": "граф невалиден",
        "details": {"issues": [{"code": "missing_start", "message": "нет старта"}]},
    }
    with pytest.raises(AgentBuilderValidationError) as exc:
        await _client(lambda r: _json(422, payload)).validate_graph(
            {"graph_json": {}}
        )
    assert exc.value.code == "invalid_graph"
    assert exc.value.issues == [
        {"code": "missing_start", "message": "нет старта"}
    ]


@pytest.mark.asyncio
async def test_422_errors_dict_flattened_to_issues():
    payload = {
        "code": "validation_error",
        "details": {"reason": "invalid_source"},
        "errors": {"context.source": ["Неизвестный source"]},
    }
    with pytest.raises(AgentBuilderValidationError) as exc:
        await _client(lambda r: _json(422, payload)).create_run(
            AgentBuilderRunRequest(graph_version=1), "key-1"
        )
    assert exc.value.issues == [
        {"field": "context.source", "message": "Неизвестный source"}
    ]
    assert exc.value.reason == "invalid_source"


@pytest.mark.asyncio
async def test_409_maps_to_conflict_with_reason():
    payload = {
        "code": "state_conflict",
        "details": {"reason": "run_not_paused"},
        "error": "запуск не на паузе",
    }
    with pytest.raises(AgentBuilderConflictError) as exc:
        await _client(lambda r: _json(409, payload)).resume_run(
            "7", {"decision": "approve"}
        )
    assert exc.value.reason == "run_not_paused"
    assert exc.value.code == "state_conflict"


@pytest.mark.asyncio
async def test_timeout_retried_then_raises_timeout():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AgentBuilderTimeoutError):
        await _client(handler).get_run("7")
    assert calls == 3


@pytest.mark.asyncio
async def test_5xx_retried_then_unavailable():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json(503, {"code": "unavailable", "error": "СОД недоступен"})

    with pytest.raises(AgentBuilderUnavailableError):
        await _client(handler).list_graphs()
    assert calls == 3


@pytest.mark.asyncio
async def test_get_retried_then_success():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _json(502, {"code": "internal_error"})
        return _json(200, _graph_payload())

    dto = await _client(handler).list_graphs()
    assert calls == 2
    assert dto.count == 1


@pytest.mark.asyncio
async def test_create_graph_not_retried():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json(503, {"code": "unavailable"})

    with pytest.raises(AgentBuilderUnavailableError):
        await _client(handler).create_graph({"name": "G", "graph": {}})
    assert calls == 1


@pytest.mark.asyncio
async def test_create_run_retried_with_same_idempotency_key():
    calls: list[tuple[str | None, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.headers.get("idempotency-key"), json.loads(request.content)))
        if len(calls) == 1:
            return _json(500, {"code": "internal_error"})
        return _json(201, {"schema_version": "agent-builder-v1", "run": {"id": 9}})

    ctx = AgentBuilderRunContext("p-1", "u-1", "u@example.com")
    dto = await _client(handler).create_run(
        AgentBuilderRunRequest(graph_version=2, input={"q": "x"}, context=ctx),
        "idem-key-1",
    )
    assert len(calls) == 2
    assert calls[0][0] == calls[1][0] == "idem-key-1"
    assert calls[0][1] == calls[1][1]
    assert calls[0][1]["context"]["source"] == "gip"
    assert dto.run_id == 9
    assert dto.http_status == 201


@pytest.mark.asyncio
async def test_validate_post_retried():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _json(503, {"code": "unavailable"})
        return _json(200, {"valid": True, "errors": [], "warnings": []})

    dto = await _client(handler).validate_graph({"graph_json": {}})
    assert calls == 2
    assert dto.valid is True


@pytest.mark.asyncio
async def test_cancel_and_resume_not_retried():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json(503, {"code": "unavailable"})

    with pytest.raises(AgentBuilderUnavailableError):
        await _client(handler).cancel_run("7")
    with pytest.raises(AgentBuilderUnavailableError):
        await _client(handler).resume_run("7", {"decision": "approve"})
    assert calls == 2


@pytest.mark.asyncio
async def test_preflight_scope_missing_blocks_without_network():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json(200, _graph_payload())

    client = _client(handler, scopes={"agent:read"})
    assert (await client.list_graphs()).count == 1
    with pytest.raises(AgentBuilderForbiddenError):
        await client.create_run(AgentBuilderRunRequest(graph_version=1), "k")
    with pytest.raises(AgentBuilderForbiddenError):
        await client.resume_run("7", {"decision": "approve"})
    assert calls == 1


@pytest.mark.asyncio
async def test_disabled_or_empty_token_never_calls_network():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json(200, _graph_payload())

    with pytest.raises(AgentBuilderDisabledError):
        await _client(handler, enabled=False).list_graphs()
    with pytest.raises(AgentBuilderDisabledError):
        await _client(handler, api_token="").list_graphs()
    assert calls == 0


@pytest.mark.asyncio
async def test_token_never_in_logs_or_errors(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        return _json(
            500,
            {"code": "internal_error", "error": f"token leaked: {TOKEN}"},
        )

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(AgentBuilderUnavailableError) as exc:
            await _client(handler, max_attempts=1).list_graphs()
    assert TOKEN not in caplog.text
    assert TOKEN not in str(exc.value)
    assert "***" in str(exc.value)


@pytest.mark.asyncio
async def test_success_log_has_no_token(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        return _json(200, _graph_payload())

    with caplog.at_level(logging.DEBUG):
        await _client(handler).list_graphs()
    assert "agent_builder GET /graphs/ -> 200" in caplog.text
    assert TOKEN not in caplog.text


@pytest.mark.asyncio
async def test_redirect_not_followed():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            302, headers={"Location": "http://evil.example/steal"}
        )

    with pytest.raises(AgentBuilderError) as exc:
        await _client(handler).list_graphs()
    assert isinstance(exc.value, AgentBuilderError)
    assert exc.value.http_status == 302
    assert calls == 1


@pytest.mark.asyncio
async def test_path_whitelist_blocks_arbitrary_proxy():
    client = _client(lambda r: _json(200, {}))
    with pytest.raises(ValueError):
        await client._request("GET", "/admin/")
    with pytest.raises(ValueError):
        await client._request("DELETE", "/runs/1/")
    with pytest.raises(ValueError):
        await client.get_graph("../../admin")
    with pytest.raises(ValueError):
        await client.get_run("1/../../x")
