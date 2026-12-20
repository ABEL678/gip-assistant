"""R2, MINOR-4 / ДГ T3(а): «403 без записи в БД» — интеграционный тест на PostgreSQL.

Реальная тестовая БД (префикс `test_`, например `DB_NAME=test_gip_assistant_r2_fix`):
роутер `/api/agent-gateway/*` монтируется в тестовый `FastAPI` со **штатными**
зависимостями (реальные сервисы, репозитории и сессии `AsyncSessionLocal`).
Подменяется только `get_app_settings` — секрет тестового сервисного JWT.

Проверяется запросами к `agent_logs` и RFI (`tasks.is_rfi = true`) до и после:
- чужой проект (существует в БД, но не в клейме `projects` токена) → 403, счётчики
  не изменились;
- legacy-токен без клейма `projects` → 403, счётчики не изменились;
- POST `agent-log` по чужому проекту → строки в `agent_logs` нет;
- успешный POST `agent-log` по разрешённому проекту → 201 и строка с `project_id`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select

from backend.src.adapters.api.dependencies import get_app_settings
from backend.src.adapters.api.routes.agent_gateway import (
    router as agent_gateway_router,
)
from backend.src.adapters.db.models.agent_log import AgentLogModel
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.security.gateway_token import issue_gateway_token
from backend.tests.spine_test_utils import seed_project

SECRET = "test-gateway-secret-db"
ALL_SCOPES = [
    "rfi:read",
    "rfi:write",
    "agentlog:read",
    "agentlog:write",
]
_PROJECT_ROUTES = [
    ("GET", "/api/agent-gateway/rfis/overdue", None),
    ("GET", "/api/agent-gateway/agent-log", None),
    ("POST", "/api/agent-gateway/rfis", {"title": "Нельзя"}),
    ("POST", "/api/agent-gateway/agent-log", {"message": "Нельзя"}),
]


def _headers(scopes: list[str], projects: list[UUID] | None) -> dict[str, str]:
    token = issue_gateway_token(
        secret=SECRET, scopes=scopes, projects=projects
    )
    return {"Authorization": f"Bearer {token}"}


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(agent_gateway_router)
    # Штатные get_db_session/сервисы/репозитории — без подмен; только секрет.
    app.dependency_overrides[get_app_settings] = lambda: SimpleNamespace(
        GATEWAY_TOKEN_SECRET=SECRET
    )
    return app


@pytest.fixture
async def projects():
    """Два проекта в реальной тестовой БД: разрешённый токену и чужой.

    Коммитятся, чтобы были видны сессиям HTTP-запроса. После теста строки
    (agent_logs, tasks, projects) удаляются — БД возвращается в исходное.
    """
    async with AsyncSessionLocal() as session:
        allowed = await seed_project(session)
        foreign = await seed_project(session)
        await session.commit()
        ids = (allowed.id, foreign.id)
    yield ids
    async with AsyncSessionLocal() as session:
        for model in (AgentLogModel, TaskModel, ProjectModel):
            await session.execute(
                delete(model).where(model.project_id.in_(ids))
                if model is not ProjectModel
                else delete(model).where(model.id.in_(ids))
            )
        await session.commit()


async def _counts(ids) -> dict[str, int]:
    """Счётчики строк: всего и по каждому из проектов (agent_logs, RFI)."""
    async with AsyncSessionLocal() as session:
        result: dict[str, int] = {
            "agent_logs_total": await session.scalar(
                select(func.count()).select_from(AgentLogModel)
            ),
            "rfi_total": await session.scalar(
                select(func.count())
                .select_from(TaskModel)
                .where(TaskModel.is_rfi.is_(True))
            ),
        }
        for name, project_id in zip(("allowed", "foreign"), ids, strict=True):
            result[f"agent_logs_{name}"] = await session.scalar(
                select(func.count())
                .select_from(AgentLogModel)
                .where(AgentLogModel.project_id == project_id)
            )
            result[f"rfi_{name}"] = await session.scalar(
                select(func.count())
                .select_from(TaskModel)
                .where(
                    TaskModel.is_rfi.is_(True),
                    TaskModel.project_id == project_id,
                )
            )
    return result


async def _request(
    client: AsyncClient, method: str, url: str, payload, pid, headers
):
    body = None
    if payload is not None:
        body = {"project_id": str(pid), **payload}
    request_url = f"{url}?project_id={pid}" if method == "GET" else url
    return await client.request(
        method, request_url, json=body, headers=headers
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "url", "payload"), _PROJECT_ROUTES)
async def test_foreign_project_403_leaves_db_untouched(
    projects, method, url, payload
):
    """Чужой (существующий в БД) проект → 403; ни одна строка не изменилась."""
    allowed, foreign = projects
    headers = _headers(ALL_SCOPES, [allowed])
    before = await _counts(projects)

    async with AsyncClient(
        transport=ASGITransport(app=_app()), base_url="http://test"
    ) as client:
        response = await _request(client, method, url, payload, foreign, headers)

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == f"project not allowed: {foreign}"
    assert await _counts(projects) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "url", "payload"), _PROJECT_ROUTES)
async def test_legacy_token_403_leaves_db_untouched(
    projects, method, url, payload
):
    """Токен без клейма `projects` → 403; ни одна строка не изменилась."""
    _allowed, foreign = projects
    headers = _headers(ALL_SCOPES, None)
    before = await _counts(projects)

    async with AsyncClient(
        transport=ASGITransport(app=_app()), base_url="http://test"
    ) as client:
        response = await _request(client, method, url, payload, foreign, headers)

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == f"project not allowed: {foreign}"
    assert await _counts(projects) == before


@pytest.mark.asyncio
async def test_forbidden_agent_log_post_creates_no_row(projects):
    """POST agent-log по чужому проекту → 403, строки в agent_logs нет."""
    allowed, foreign = projects
    before = await _counts(projects)

    async with AsyncClient(
        transport=ASGITransport(app=_app()), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/agent-gateway/agent-log",
            headers=_headers(["agentlog:write"], [allowed]),
            json={"project_id": str(foreign), "message": "не должно попасть"},
        )

    assert response.status_code == 403, response.text
    after = await _counts(projects)
    assert after == before
    assert after["agent_logs_foreign"] == 0
    # Контроль запросом к самой таблице: строки с этим project_id нет.
    async with AsyncSessionLocal() as session:
        rows = await session.scalar(
            select(func.count())
            .select_from(AgentLogModel)
            .where(AgentLogModel.project_id == foreign)
        )
    assert rows == 0


@pytest.mark.asyncio
async def test_allowed_project_agent_log_post_creates_row(projects):
    """Контроль: POST agent-log по разрешённому проекту → 201 и строка в БД."""
    allowed, foreign = projects
    before = await _counts(projects)

    async with AsyncClient(
        transport=ASGITransport(app=_app()), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/agent-gateway/agent-log",
            headers=_headers(["agentlog:write"], [allowed]),
            json={
                "project_id": str(allowed),
                "message": "уведомление агенту",
                "entity_type": "rfi",
            },
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["project_id"] == str(allowed)
    assert body["action"] == "notify"

    after = await _counts(projects)
    assert after["agent_logs_total"] == before["agent_logs_total"] + 1
    assert after["agent_logs_allowed"] == before["agent_logs_allowed"] + 1
    assert after["agent_logs_foreign"] == before["agent_logs_foreign"]
    assert after["rfi_total"] == before["rfi_total"]

    async with AsyncSessionLocal() as session:
        row = (
            await session.execute(
                select(AgentLogModel).where(
                    AgentLogModel.project_id == allowed
                )
            )
        ).scalars().one()
    assert row.project_id == allowed
    assert row.action == "notify"
    assert row.entity_type == "rfi"
    assert row.evidence == {"message": "уведомление агенту"}
    assert row.created_at is not None
    assert row.created_at.tzinfo is not None
    assert row.created_at <= datetime.now(UTC)
    assert row.agent_name == "rfi_agent"
    assert row.result == "success"
