"""Общий harness HTTP-тестов G-B08 (реальная тестовая БД + живые гварды).

Не pytest-модуль: импортируется тестами `test_management_decisions_api.py`
и `test_management_decision_plan_api.py`. Приложение собирается из настоящих
роутеров (`release_stages` + `spine`), живой `enforce_ownership` читает
реальные репозитории тестовой сессии; подменяются только актор, сессия
(та же `spine_session` с SAVEPOINT-откатом) и транспорт спайна (`FakeSpinePort`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_db_session,
    get_spine_port,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.decision_journal import (
    router as decision_journal_router,
)
from backend.src.adapters.api.routes.release_stages import (
    router as release_stages_router,
)
from backend.src.adapters.api.routes.spine import router as spine_router
from backend.src.adapters.db.models.organization import (
    Organization as OrganizationModel,
)
from backend.src.adapters.db.repositories.project_member_repo import (
    SqlAlchemyProjectMemberRepository,
)
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_backlog_item,
    seed_project,
    seed_stage,
    seed_user,
)


class DecisionApi:
    """ASGI-приложение с живыми гвардами поверх тестовой сессии."""

    def __init__(self, session: Any) -> None:
        self.session = session
        self.port = FakeSpinePort()
        self.actor: User | None = None
        self.app = self._build()

    def _build(self) -> FastAPI:
        app = FastAPI()
        app.include_router(release_stages_router)
        app.include_router(spine_router)
        app.include_router(decision_journal_router)
        app.dependency_overrides[get_current_user] = lambda: self.actor
        app.dependency_overrides[get_spine_port] = lambda: self.port

        async def _session():
            # Та же сессия с SAVEPOINT: запрос не коммитит, откат — в фикстуре.
            yield self.session

        app.dependency_overrides[get_db_session] = _session
        register_spine_exception_handlers(app)
        return app

    def as_user(self, user: User) -> None:
        self.actor = user

    async def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test"
        ) as client:
            return await client.request(method, path, json=body, params=params)


async def seed_member(
    session: Any,
    project_id: UUID,
    user: User,
    role: ProjectMemberRole,
) -> ProjectMember:
    return await SqlAlchemyProjectMemberRepository(session).upsert(
        ProjectMember(
            project_id=project_id, user_id=user.id, role_in_project=role
        )
    )


@dataclass
class Env:
    api: DecisionApi
    project: Any
    stage: Any
    item: Any
    item2: Any
    gip: User
    admin: User
    lead: User
    observer: User
    org_head: User


async def make_env(session: Any) -> Env:
    """Проект + этап + два элемента состава + пользователи и членства.

    G-B07: проект и не-административные акторы — в одной явно заданной
    организации. Иначе `can_access_project` отвечает отказом (NULL → fail-closed)
    и положительные кейсы G-B08 проверяли бы 404 вместо контура решений.
    `ADMIN` — глобальная роль владельца, организация ему не нужна.
    """
    api = DecisionApi(session)
    project = await seed_project(session)
    org = OrganizationModel(name=f"G-B08 org {uuid4().hex[:8]}")
    session.add(org)
    await session.flush()
    project.organization_id = org.id
    await session.flush()
    stage = await seed_stage(session, project.id)
    item = await seed_backlog_item(session, project.id, stage.id)
    item2 = await seed_backlog_item(
        session,
        project.id,
        stage.id,
        formulation="Второй элемент состава работ этапа",
    )
    gip = await seed_user(session, UserRole.GIP)
    admin = await seed_user(session, UserRole.ADMIN)
    lead = await seed_user(session, UserRole.GROUP_LEAD)
    observer = await seed_user(session, UserRole.OBSERVER)
    org_head = await seed_user(session, UserRole.ORG_HEAD)
    for member in (gip, lead, observer, org_head):
        member.organization_id = org.id
    await session.flush()
    await seed_member(session, project.id, gip, ProjectMemberRole.GIP)
    await seed_member(session, project.id, lead, ProjectMemberRole.GROUP_LEAD)
    await seed_member(session, project.id, observer, ProjectMemberRole.OBSERVER)
    await seed_member(session, project.id, org_head, ProjectMemberRole.OBSERVER)
    return Env(
        api=api,
        project=project,
        stage=stage,
        item=item,
        item2=item2,
        gip=gip,
        admin=admin,
        lead=lead,
        observer=observer,
        org_head=org_head,
    )


def decision_body(stage_id: UUID, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "release_stage_id": str(stage_id),
        "formulation": "Решение по составу работ этапа ПД",
        "basis": "rule",
        "basis_ref": "правило-1",
        "rationale": "Обоснование управленческого решения",
    }
    body.update(overrides)
    return body


def item_body(backlog_item_id: UUID, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "backlog_item_id": str(backlog_item_id),
        "plan_start_date": "2026-02-01",
        "plan_end_date": "2026-03-01",
        "man_hours": "40.00",
        "dod_criteria": ["Документация передана в СОД"],
        "priority": 1,
        "order_index": 1,
    }
    body.update(overrides)
    return body


async def create_decision(env: Env, **overrides: Any) -> dict[str, Any]:
    env.api.as_user(env.lead)
    response = await env.api.request(
        "POST",
        f"/api/projects/{env.project.id}/management-decisions",
        decision_body(env.stage.id, **overrides),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def approve(env: Env, decision_id: str, **body: Any) -> httpx.Response:
    env.api.as_user(env.gip)
    return await env.api.request(
        "POST",
        f"/api/management-decisions/{decision_id}/approve",
        body or None,
    )


async def create_plan(env: Env, decision_id: str, **body: Any) -> dict[str, Any]:
    env.api.as_user(env.gip)
    response = await env.api.request(
        "POST",
        f"/api/projects/{env.project.id}/management-decisions/"
        f"{decision_id}/implementation-plans",
        body,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_item(
    env: Env, plan_id: str, backlog_item_id: UUID, **overrides: Any
) -> dict[str, Any]:
    env.api.as_user(env.gip)
    response = await env.api.request(
        "POST",
        f"/api/projects/{env.project.id}/implementation-plans/{plan_id}/items",
        item_body(backlog_item_id, **overrides),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def transitions(env: Env, decision_id: str) -> list[dict[str, Any]]:
    env.api.as_user(env.gip)
    response = await env.api.request(
        "GET", f"/api/management-decisions/{decision_id}/transitions"
    )
    assert response.status_code == 200, response.text
    return response.json()


async def journal(
    env: Env, **params: Any
) -> list[dict[str, Any]]:
    env.api.as_user(env.gip)
    response = await env.api.request(
        "GET",
        f"/api/projects/{env.project.id}/decision-journal",
        params=params,
    )
    assert response.status_code == 200, response.text
    return response.json()


async def ready_decision_with_plan(env: Env) -> tuple[dict, dict, dict]:
    """Черновик → approved → план → строка → ready. Возвращает (dec, plan, item)."""
    decision = await create_decision(env)
    approved = await approve(env, decision["id"], reason="согласовано ГИП")
    assert approved.status_code == 200, approved.text
    plan = await create_plan(env, decision["id"])
    item = await add_item(env, plan["id"], env.item.id)
    ready = await env.api.request(
        "POST",
        f"/api/projects/{env.project.id}/implementation-plans/{plan['id']}/ready",
        {"reason": "план собран"},
    )
    assert ready.status_code == 200, ready.text
    return decision, ready.json(), item
