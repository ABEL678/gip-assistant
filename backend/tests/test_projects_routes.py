"""Тест роутов POST/GET /api/projects (6.14a level, R1.5 seed, П-1 владелец).

После гейта П-1 создание проекта идёт через доменный `ProjectService`
(`create_project`), который пишет и `owner_user_id`, и членство
`project_members(role_in_project='gip')`. Роут проверяется через подмену
`get_project_service` — сама двойная запись проверяется на живой БД в
`test_project_members.py`.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.dependencies import (
    get_project_repo,
    get_project_section_repo,
    get_project_service,
)
from backend.src.adapters.api.routes.projects import router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ProjectMemberRole,
    StageType,
)
from backend.tests.auth_test_utils import TEST_USER, apply_auth_overrides


def _app(
    repo: AsyncMock,
    section_repo: AsyncMock,
    member_repo: AsyncMock,
) -> FastAPI:
    """Приложение из одного роутера с замоканными репозиториями."""
    app = FastAPI()
    app.include_router(router)
    apply_auth_overrides(app)
    app.dependency_overrides[get_project_repo] = lambda: repo
    app.dependency_overrides[get_project_section_repo] = lambda: section_repo
    app.dependency_overrides[get_project_service] = lambda: ProjectService(
        project_repo=repo,
        member_repo=member_repo,
        # Созданию проекта репозиторий пользователей не нужен: он появился в
        # сервисе для проверки цели смены владельца (аудит F-1).
        user_repo=AsyncMock(),
    )
    return app


def _repo_mock() -> AsyncMock:
    repo = AsyncMock()

    async def _save(project: Project) -> Project:
        project.id = project.id or uuid4()
        project.created_at = datetime.now(UTC)
        project.updated_at = datetime.now(UTC)
        return project

    repo.save.side_effect = _save
    return repo


def _member_repo_mock() -> AsyncMock:
    """Репозиторий членства: `upsert` возвращает сохранённое членство."""

    async def _upsert(member: ProjectMember) -> ProjectMember:
        return member

    member_repo = AsyncMock()
    member_repo.upsert.side_effect = _upsert
    return member_repo


def _section_repo_mock(codes: list[str] | None = None) -> AsyncMock:
    """Репозиторий разделов: сид читает проект и создаёт недостающие разделы."""
    section_repo = AsyncMock()
    section_repo.list_by_project.return_value = []
    section_repo.list_fact_codes.return_value = codes or []

    async def _save(section):
        return section

    section_repo.save.side_effect = _save
    return section_repo


@pytest.mark.asyncio
async def test_create_project_with_red_security_level():
    """POST /api/projects передаёт data_security_level в домен и ответ."""
    repo = _repo_mock()

    app = _app(repo, _section_repo_mock(), _member_repo_mock())

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/projects",
            json={
                "name": "Test Project",
                "code": "TEST-RED",
                "data_security_level": "red",
            },
        )

    assert response.status_code == 201
    assert response.json()["data_security_level"] == "red"

    saved = repo.save.call_args.args[0]
    assert saved.data_security_level is DataSecurityLevel.RED


@pytest.mark.asyncio
async def test_create_project_writes_gip_membership_for_owner():
    """П-1: роут создаёт проект с владельцем и членством `gip` этого владельца.

    Проверяется именно порядок «проект → членство» в одной сессии: сервис
    получает `saved.id` (id проекта) и пишет членство с `user_id` текущего
    пользователя и `role_in_project='gip'`.
    """
    repo = _repo_mock()
    member_repo = _member_repo_mock()

    app = _app(repo, _section_repo_mock(), member_repo)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/projects",
            json={"name": "Проект П-1", "code": "TEST-P1"},
        )

    assert response.status_code == 201
    saved = repo.save.call_args.args[0]
    assert saved.owner_user_id == TEST_USER.id

    member_repo.upsert.assert_awaited_once()
    member = member_repo.upsert.await_args.args[0]
    assert member.project_id == saved.id
    assert member.user_id == TEST_USER.id
    assert member.role_in_project is ProjectMemberRole.GIP


@pytest.mark.asyncio
async def test_create_project_seeds_sections_by_stage():
    """Новый проект ПД получает 13 разделов пресета СОД, РД — 11 (Г1).

    Пресет — зеркало СОД (контракт ред. 2.5, §8 Г1/Г2): ПД-набор нелинейного
    объекта — 13 кодов справочника, РД — 11 марок. Кодов вне словаря СОД (`СХ`,
    `ИО`, `ЭС`, `ЭОМ`, `ОВ`, `ВК`, `СС`, `ГС`, `ТК`, `ПОД`) в пресете больше нет.
    """
    repo = _repo_mock()
    section_repo = _section_repo_mock()

    app = _app(repo, section_repo, _member_repo_mock())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        pd_response = await client.post(
            "/api/projects",
            json={"name": "Проект ПД", "code": "TEST-PD", "stage": "PD"},
        )
        rd_response = await client.post(
            "/api/projects",
            json={"name": "Проект РД", "code": "TEST-RD", "stage": "RD"},
        )

    assert pd_response.status_code == 201
    assert rd_response.status_code == 201
    # Первый вызов — ПД-пресет (13 разделов), второй — РД-пресет (11).
    created_codes = [
        call.args[0].code for call in section_repo.save.await_args_list
    ]
    assert len(created_codes) == 24
    pd_project_id = repo.save.await_args_list[0].args[0].id
    pd_sections = [
        call.args[0].code
        for call in section_repo.save.await_args_list
        if call.args[0].project_id == pd_project_id
    ]
    assert {"ПЗ", "ПЗУ", "ИОС", "ТХ", "ТБЭ", "СМ", "ИД"} <= set(pd_sections)
    # Коды вне словаря СОД из пресета убраны (Г1). `ВК`/`ОВ`/`СС` — законные
    # марки РД, поэтому проверка ограничена ПД-проектом.
    assert not {"СХ", "ИО", "ЭС", "ЭОМ", "ОВ", "ВК", "СС", "ГС", "ТК", "ПОД"} & set(
        pd_sections
    )
    assert {"КЖ", "КМ", "СПА", "АК"} <= set(created_codes)

    # Пресет выбран по стадии: РД-проект не получил ПЗ (он есть только в ПД).
    rd_project_id = repo.save.await_args_list[1].args[0].id
    rd_sections = [
        call.args[0].code
        for call in section_repo.save.await_args_list
        if call.args[0].project_id == rd_project_id
    ]
    assert len(rd_sections) == 11
    assert "ПЗ" not in rd_sections


@pytest.mark.asyncio
async def test_create_project_keeps_stage_default():
    """Без стадии проект создаётся как ПД и получает ПД-пресет (13 кодов)."""
    repo = _repo_mock()
    section_repo = _section_repo_mock()

    app = _app(repo, section_repo, _member_repo_mock())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/projects",
            json={"name": "Проект без стадии", "code": "TEST-DEFAULT"},
        )

    assert response.status_code == 201
    assert repo.save.await_args.args[0].stage is StageType.PD
    assert len(section_repo.save.await_args_list) == 13
