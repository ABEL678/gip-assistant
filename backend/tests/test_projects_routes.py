"""Тест роутов POST/GET /api/projects (6.14a level, R1.5 seed, П-1 владелец).

После гейта П-1 создание проекта идёт через доменный `ProjectService`
(`create_project`), который пишет и `owner_user_id`, и членство
`project_members(role_in_project='gip')`. Роут проверяется через подмену
`get_project_service` — сама двойная запись проверяется на живой БД в
`test_project_members.py`.

Пилот долга №1: гвард (`enforce_ownership`) здесь **живой**, общего хелпера
`apply_auth_overrides` в модуле нет. Подменены только актор, сессия и
репозитории, которые гвард читает, поэтому решение о доступе принимает
доменная политика (`domain/services/project_access.py`). `POST /api/projects`
не несёт path-идентификатора, для гварда это fail-open; ветка `project_id`
(чтение проекта) проверяется парными кейсами ниже.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_project_section_repo,
    get_project_service,
)
from backend.src.adapters.api.routes.projects import router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ProjectMemberRole,
    StageType,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]`, поэтому с ролью ниже ГИП парный
# положительный кейс ловил бы 403 от ролевого гейта, а негативный — 403
# вместо 404 от гварда (риск 6 отчёта по инвентаризации).
ACTOR_ROLE = UserRole.GIP


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _project(project_id: UUID | None = None, owner_user_id: UUID | None = None):
    return Project(
        id=project_id or uuid4(),
        name="P",
        code="P",
        owner_user_id=owner_user_id or uuid4(),
        organization_id=DEFAULT_ORG,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _project_repo_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует."""

    async def _get_by_id(project_id):
        return _project(project_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _member_repo_stub(member_project_id: UUID | None) -> AsyncMock:
    """Членство только в проекте `member_project_id`.

    Ключ по id проекта — не подгонка, а предмет проверки: если фейк начнёт
    отдавать членство на любой проект (мутация M3), негативные кейсы обязаны
    упасть. `None` — «членства нет нигде».
    """

    async def _get_by_project_and_user(project_id, user_id):
        if member_project_id is not None and project_id == member_project_id:
            return ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


def _app(
    repo: AsyncMock,
    section_repo: AsyncMock,
    member_repo: AsyncMock,
    *,
    actor: User = TEST_USER,
    member_project_id: UUID | None = None,
) -> FastAPI:
    """Приложение из одного роутера с замоканными репозиториями.

    Гвард живой: подменяются `get_current_user`, `get_db_session` и те
    репозитории, которые читает `enforce_ownership`.
    """
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_project_id)
    )
    app.dependency_overrides[get_project_section_repo] = lambda: section_repo
    app.dependency_overrides[get_project_service] = lambda: ProjectService(
        project_repo=repo,
        member_repo=member_repo,
        # Созданию проекта репозиторий пользователей не нужен: он появился в
        # сервисе для проверки цели смены владельца (аудит F-1).
        user_repo=AsyncMock(),
    )
    return app


def _repo_mock(*, taken_code: str | None = None) -> AsyncMock:
    repo = AsyncMock()

    async def _save(project: Project) -> Project:
        project.id = project.id or uuid4()
        project.created_at = datetime.now(UTC)
        project.updated_at = datetime.now(UTC)
        return project

    async def _get_by_code(code: str):
        # Код занят проверкой уникальности (аудит 15.12.2026, MAJOR-4):
        # по умолчанию кода нет ни у одного проекта.
        if taken_code is not None and code == taken_code:
            return _project(uuid4())
        return None

    repo.save.side_effect = _save
    repo.get_by_code.side_effect = _get_by_code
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


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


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
async def test_create_project_with_taken_code_409():
    """Занятый код проекта — явный отказ `409`, а не вторая строка (MAJOR-4).

    Код проекта — адрес спайновских pull-маршрутов, и по нему гвард разрешает
    периметр: два проекта с одним кодом сделали бы адрес двусмысленным
    (аудит 15.12.2026, MAJOR-4). Кейс падает, если убрать проверку
    `_ensure_code_free` в `ProjectService.create_project` — тогда проект
    создаётся второй раз с тем же адресом (`201`).
    """
    repo = _repo_mock(taken_code="TEST-DUP")
    app = _app(repo, _section_repo_mock(), _member_repo_mock())

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/projects",
            json={"name": "Дубль", "code": "TEST-DUP"},
        )

    assert response.status_code == 409, response.text
    assert "TEST-DUP" in response.json()["detail"]
    assert repo.save.await_count == 0, "проект с занятым кодом не сохраняется"


@pytest.mark.asyncio
async def test_create_project_writes_gip_membership_for_owner():
    """П-1: роут пишет владельца и членство `gip`, и оно же открывает доступ.

    Две части, обе обязательные (прежняя версия кейса зеленела только за счёт
    двойной записи членства, ничего не говоря о доступе):

    1. **Бизнес-логика П-1** — проект и членство в одной сессии: сервис
       получает `saved.id` и пишет членство с `user_id` текущего пользователя
       и `role_in_project='gip'`;
    2. **Следствие для изоляции** — парные кейсы через живой гвард: тот, кому
       членство записано, читает созданный проект (200), а другой ГИП без
       членства получает 404 с телом `NOT_FOUND_DETAIL`. Без второй части
       кейс доказывал бы только запись, и снятие `ensure_access` его бы не
       роняло.

    Создатель — ГИП, а не `TEST_USER` (ADMIN): администратор обходит политику
    доступа, и положительный кейс проходил бы по чужой причине.
    """
    repo = _repo_mock()
    member_repo = _member_repo_mock()
    owner = User(
        id=uuid4(),
        name="gip-owner",
        role=ACTOR_ROLE,
        organization_id=DEFAULT_ORG,
    )

    app = _app(repo, _section_repo_mock(), member_repo, actor=owner)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/projects",
            json={"name": "Проект П-1", "code": "TEST-P1"},
        )

    assert response.status_code == 201, response.text
    saved = repo.save.call_args.args[0]
    assert saved.owner_user_id == owner.id

    member_repo.upsert.assert_awaited_once()
    member = member_repo.upsert.await_args.args[0]
    assert member.project_id == saved.id
    assert member.user_id == owner.id
    assert member.role_in_project is ProjectMemberRole.GIP

    # (2) Парные кейсы: записанное членство — то, что открывает проект.
    member_app = _app(
        repo,
        _section_repo_mock(),
        member_repo,
        actor=owner,
        member_project_id=saved.id,
    )
    own = await _request(member_app, "GET", f"/api/projects/{saved.id}")
    assert own.status_code == 200, own.text

    stranger = User(
        id=uuid4(),
        name="gip-stranger",
        role=ACTOR_ROLE,
        organization_id=DEFAULT_ORG,
    )
    stranger_app = _app(
        repo,
        _section_repo_mock(),
        member_repo,
        actor=stranger,
        member_project_id=uuid4(),
    )
    foreign = await _request(stranger_app, "GET", f"/api/projects/{saved.id}")
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["detail"] == NOT_FOUND_DETAIL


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


# ============================================================
# Изоляция чтения проекта по членству (пилот долга №1)
# ============================================================


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1, п.4).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутера: тогда изоляционные кейсы модуля снова ничего не докажут.
    """
    app = _app(_repo_mock(), _section_repo_mock(), _member_repo_mock())

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    router_guards = {item.dependency for item in router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер проектов потерял гвард изоляции: изоляционные кейсы модуля "
        "перестанут что-либо доказывать"
    )


async def test_member_reads_own_project():
    """Участник проекта видит его: основание — членство, роль ГИП."""
    actor = User(
        id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    project_id = uuid4()
    app = _app(
        _repo_mock(),
        _section_repo_mock(),
        _member_repo_mock(),
        actor=actor,
        member_project_id=project_id,
    )

    response = await _request(app, "GET", f"/api/projects/{project_id}")

    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(project_id)


async def test_foreign_project_returns_404_not_403():
    """Нет членства — 404 с телом гварда, а не 403 от ролевого гейта.

    Тело `NOT_FOUND_DETAIL` отличает отказ изоляции от собственного 404
    роута («Project ... not found»): иначе кейс зеленел бы по чужой причине.
    """
    actor = User(
        id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    own_project_id = uuid4()
    foreign_project_id = uuid4()
    app = _app(
        _repo_mock(),
        _section_repo_mock(),
        _member_repo_mock(),
        actor=actor,
        member_project_id=own_project_id,
    )

    response = await _request(app, "GET", f"/api/projects/{foreign_project_id}")

    assert response.status_code == 404, response.text
    assert response.status_code != 403
    assert response.json()["detail"] == NOT_FOUND_DETAIL


async def test_admin_reads_foreign_project():
    """Администратор видит чужой проект без членства (исключение политики)."""
    admin = User(id=uuid4(), name="admin", role=UserRole.ADMIN)
    app = _app(_repo_mock(), _section_repo_mock(), _member_repo_mock(), actor=admin)

    response = await _request(app, "GET", f"/api/projects/{uuid4()}")

    assert response.status_code == 200, response.text
