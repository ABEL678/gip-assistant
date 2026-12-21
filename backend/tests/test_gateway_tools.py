"""Тесты ядра Tool gateway: mock-backend на httpx.MockTransport.

Пакет `gip_mcp_gateway` устанавливается отдельно (`pip install -e
"gip-mcp-gateway"`), поэтому без установки эти тесты падают на ImportError —
это ожидаемо (см. `docs/tasks/4.3_plan.md` §7).
"""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from gip_mcp_gateway.backend_client import BackendClient
from gip_mcp_gateway.tools import (
    LOG_LIMIT,
    ToolError,
    ToolInputError,
    create_rfi,
    read_rfi_remarks,
    send_notification,
)

SERVICE_TOKEN = "service-token-for-tests"

Handler = Callable[[httpx.Request], httpx.Response]


@asynccontextmanager
async def _backend(
    handler: Handler,
    calls: list[httpx.Request] | None = None,
) -> AsyncIterator[BackendClient]:
    """BackendClient поверх httpx.MockTransport (без сети и docker)."""

    def _handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return handler(request)

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://backend"
    ) as http_client:
        yield BackendClient(
            base_url="http://backend",
            service_token=SERVICE_TOKEN,
            client=http_client,
        )


def _overdue(project_id) -> list[dict]:
    return [
        {
            "id": str(uuid4()),
            "project_id": str(project_id),
            "title": "Запрос по КР",
            "rfi_due_date": "2026-12-01",
            "rfi_state": "open",
        }
    ]


# ---------- read_rfi_remarks ----------


@pytest.mark.asyncio
async def test_read_rfi_remarks_calls_backend():
    """GET /api/agent-gateway/rfis/overdue + Bearer сервисного токена → маппинг."""
    project_id = uuid4()
    overdue = _overdue(project_id)
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/agent-gateway/rfis/overdue"
        assert request.url.params["project_id"] == str(project_id)
        assert request.headers["authorization"] == f"Bearer {SERVICE_TOKEN}"
        return httpx.Response(200, json=overdue)

    async with _backend(handler, calls) as client:
        result = await read_rfi_remarks(client, str(project_id))

    assert result == {"overdue": overdue}
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_read_rfi_remarks_include_log():
    """include_log=True — второй вызов: журнал проекта с лимитом LOG_LIMIT."""
    project_id = uuid4()
    log_entry = {"id": str(uuid4()), "action": "notify", "result": "success"}
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/agent-gateway/rfis/overdue":
            return httpx.Response(200, json=[])
        assert request.url.path == "/api/agent-gateway/agent-log"
        assert request.url.params["project_id"] == str(project_id)
        assert request.url.params["limit"] == str(LOG_LIMIT)
        return httpx.Response(200, json=[log_entry])

    async with _backend(handler, calls) as client:
        result = await read_rfi_remarks(
            client, str(project_id), include_log=True
        )

    assert result == {"overdue": [], "log": [log_entry]}
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_read_rfi_remarks_invalid_uuid_without_backend():
    """Невалидный project_id — ToolInputError, backend не вызывался."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(200, json=[])

    async with _backend(handler, calls) as client:
        with pytest.raises(ToolInputError):
            await read_rfi_remarks(client, "not-a-uuid")

    assert calls == []


# ---------- create_rfi ----------


@pytest.mark.asyncio
async def test_create_rfi_maps_payload():
    """POST /api/agent-gateway/rfis: тело 1:1 с аргументами Tool."""
    project_id = uuid4()
    decision_id = uuid4()
    created = {
        "id": str(uuid4()),
        "project_id": str(project_id),
        "title": "Уточнить узел КР",
    }
    expected_payload = {
        "project_id": str(project_id),
        "title": "Уточнить узел КР",
        "rfi_cause_decision_id": str(decision_id),
        "rfi_cause_goal_id": None,
        "rfi_due_date": "2026-12-31",
        "rfi_state": "open",
        "deadline": None,
        "assignee_id": None,
        "is_complex": False,
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/agent-gateway/rfis"
        assert json.loads(request.content) == expected_payload
        return httpx.Response(201, json=created)

    async with _backend(handler, calls) as client:
        result = await create_rfi(
            client,
            project_id=str(project_id),
            title="Уточнить узел КР",
            rfi_cause_decision_id=str(decision_id),
            rfi_due_date="2026-12-31",
            rfi_state="open",
            is_complex=False,
        )

    assert result == created
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_create_rfi_backend_400():
    """400 от backend (ValueError домена) → ToolError с текстом, без повторов."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400, json={"detail": "Нужна причина RFI: решение или цель"}
        )

    async with _backend(handler, calls) as client:
        with pytest.raises(ToolError, match="причина RFI"):
            await create_rfi(
                client, project_id=str(uuid4()), title="Без причины"
            )

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_create_rfi_conflict_409():
    """409 → «conflict» в тексте ошибки Tool, повторов нет."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"detail": "conflict"})

    async with _backend(handler, calls) as client:
        with pytest.raises(ToolError, match="conflict"):
            await create_rfi(
                client, project_id=str(uuid4()), title="Дубль"
            )

    assert len(calls) == 1


# ---------- create_rfi: начальное состояние только open (MAJOR-1) ----------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state",
    [
        "escalated",
        "closed",
        "answered",
        "registered",
        "sent",
        "ESCALATED",
        "unknown",
    ],
)
async def test_create_rfi_rejects_non_open_state_without_backend(state):
    """Агент не может создать RFI сразу в привилегированном/терминальном
    состоянии: ToolInputError до обращения к backend (вызовов нет)."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(201, json={})

    async with _backend(handler, calls) as client:
        with pytest.raises(ToolInputError, match="rfi_state"):
            await create_rfi(
                client,
                project_id=str(uuid4()),
                title="Нельзя эскалировать сразу",
                rfi_state=state,
            )

    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [None, "", "open", "OPEN"])
async def test_create_rfi_forces_open_state(state):
    """None/пусто/open → в payload backend уходит ровно ``open``."""
    project_id = uuid4()
    calls: list[httpx.Request] = []
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen.append(payload)
        assert payload["rfi_state"] == "open"
        return httpx.Response(
            201,
            json={
                "id": str(uuid4()),
                "project_id": str(project_id),
                "title": "ok",
            },
        )

    async with _backend(handler, calls) as client:
        await create_rfi(
            client,
            project_id=str(project_id),
            title="ok",
            rfi_state=state,
        )

    assert len(calls) == 1
    assert len(seen) == 1
    assert seen[0]["rfi_state"] == "open"


# ---------- send_notification ----------


@pytest.mark.asyncio
async def test_send_notification_writes_agent_log():
    """POST /api/agent-gateway/agent-log: проект/сущность/message 1:1."""
    project_id = uuid4()
    entity_id = uuid4()
    expected_payload = {
        "project_id": str(project_id),
        "entity_type": "rfi",
        "entity_id": str(entity_id),
        "message": "RFI просрочен на 5 дней",
    }
    saved = {
        "id": str(uuid4()),
        "action": "notify",
        "agent_name": "rfi_agent",
        "evidence": {"message": expected_payload["message"]},
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/agent-gateway/agent-log"
        assert json.loads(request.content) == expected_payload
        return httpx.Response(201, json=saved)

    async with _backend(handler, calls) as client:
        result = await send_notification(
            client,
            project_id=str(project_id),
            entity_type="rfi",
            entity_id=str(entity_id),
            message=expected_payload["message"],
        )

    assert result == saved
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_send_notification_invalid_entity_id_without_backend():
    """Невалидный entity_id — ToolInputError, backend не вызывался."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(201, json={})

    async with _backend(handler, calls) as client:
        with pytest.raises(ToolInputError):
            await send_notification(client, entity_id="bad-uuid")

    assert calls == []
