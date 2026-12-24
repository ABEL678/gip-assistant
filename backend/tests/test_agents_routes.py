"""Тесты роутов агента RFI (14 тестов): коды ответов, 401, изоляция проекта.

httpx.AsyncClient + ASGITransport (FastAPI 0.143.x несовместим с TestClient).

Долг №1, батч 4 (ветка `fix/gip-isolation-batch4`): гвард
(`enforce_ownership`) здесь **живой** — прямой подмены гварда в
`dependency_overrides` у модуля больше нет. Подменяются
только актор, сессия и репозитории, которые читает гвард; решение о доступе
принимает доменная политика (`domain/services/project_access.py`).

Периметр агента задаётся **query-параметром** `project_id`, поэтому пары
«участник / чужой» строятся на нём: `POST /rfi/run`, `GET /rfi/overdue` и
`GET /rfi/log?project_id=...` дают участнику 200 и чужому 404 с телом
`NOT_FOUND_DETAIL`. Журнал **без** `project_id` — не изоляция проекта, а
глобальное чтение: его решает матрица прав (`READ_GLOBAL_JOURNALS` у `GIP` и
`ADMIN`), поэтому пары 404 там нет, а отказ роли (`OBSERVER` → 403)
зафиксирован отдельным кейсом.

Доказательство, что кейсы измеряют именно защиту: фейки репозиториев отдают
**существующий** проект, поэтому единственный источник 404 в негативном кейсе
— решение политики доступа, а не «объекта нет» (мутации M1/M2 в записке
`_analysis/gip_debt1_batch4.md`).
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_db_session,
    get_rfi_agent_service,
)
from backend.src.adapters.api.routes.agents import router as agents_router
from backend.src.domain.entities.decision_journal import RfiEscalationItem
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.services.rfi_agent_service import RfiAgentRunResult
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RfiState,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

TODAY = date(2026, 12, 8)

#: «Членство в любом проекте» — фейк для бизнес-кейсов модуля: они проверяют
#: форму ответа, а не изоляцию.
_PERMISSIVE = object()

#: Шаблоны маршрутов агента с периметром в query (`{}` — id проекта).
AGENT_PROJECT_PATHS = [
    ("POST", "/api/agents/rfi/run?project_id={}", 200),
    ("GET", "/api/agents/rfi/overdue?project_id={}", 200),
    ("GET", "/api/agents/rfi/log?project_id={}", 200),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_task(
    *,
    project_id=None,
    state: RfiState = RfiState.ESCALATED,
    due: date = date(2026, 12, 1),
    title: str = "RFI",
) -> Task:
    return Task(
        id=uuid4(),
        project_id=project_id or uuid4(),
        title=title,
        is_rfi=True,
        rfi_state=state,
        rfi_due_date=due,
        rfi_cause_decision_id=uuid4(),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _project_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует."""

    async def _get_by_id(project_id):
        return Project(
            id=project_id,
            name="P",
            code="P",
            owner_user_id=uuid4(),
            organization_id=DEFAULT_ORG,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _member_repo_stub(scope) -> AsyncMock:
    """Членство актора: `_PERMISSIVE` — везде, id проекта — только там, None — нигде.

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект, обязан ронять негативные кейсы.
    """

    async def _get_by_project_and_user(project_id, user_id):
        if scope is _PERMISSIVE or project_id == scope:
            return ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


def _app(*, service, actor: User = TEST_USER, member_scope=_PERMISSIVE) -> FastAPI:
    """Приложение из роутера агента с живым гвардом изоляции."""
    app = FastAPI()
    app.include_router(agents_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[get_rfi_agent_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


@pytest.fixture
def mock_service() -> AsyncMock:
    service = AsyncMock()
    service.run = AsyncMock()
    service.list_overdue = AsyncMock()
    service.list_log = AsyncMock()
    return service


@pytest.fixture
def user() -> User:
    """ГИП: ручной запуск агента — мутация (`POST`), матрица прав (R3.1)
    закрывает её наблюдателю, поэтому роль задаётся явно, а не по умолчанию.
    """
    return User(
        name="ГИП",
        email="gip@example.com",
        role=UserRole.GIP,
        organization_id=DEFAULT_ORG,
    )


@pytest.fixture
async def client(mock_service, user):
    """Клиент с живым гвардом и подменённым сервисом агента."""
    app = _app(service=mock_service, actor=user)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
async def no_auth_client():
    """Клиент без подмены get_current_user — реальный 401-периметр."""
    app = FastAPI()
    app.include_router(agents_router)

    # Сессия БД не нужна: 401 отдаётся до обращения к данным.
    app.dependency_overrides[get_db_session] = _empty_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ---------- POST /api/agents/rfi/run ----------


@pytest.mark.asyncio
async def test_run_returns_result(client, mock_service, user):
    """POST /run (G-B05) — 200: предложение эскалации, без мутаций RFI."""
    project_id = uuid4()
    rfi = _make_task(project_id=project_id, state=RfiState.OPEN)
    item = RfiEscalationItem(
        rfi_id=rfi.id,
        title=rfi.title,
        rfi_state="open",
        rfi_due_date="2026-12-01",
        days_overdue=7,
        basis="Просрочка: срок ответа 2026-12-01, просрочено на 7 дн.",
        consequence="После подтверждения RFI переводится в состояние «escalated».",
        cause_type="decision",
        cause_id=rfi.rfi_cause_decision_id,
    )
    proposal_id = uuid4()
    mock_service.run.return_value = RfiAgentRunResult(
        project_id=project_id,
        checked=2,
        proposal_id=proposal_id,
        items=(item,),
        status="proposed",
        log_id=uuid4(),
    )

    response = await client.post(
        f"/api/agents/rfi/run?project_id={project_id}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["agent_name"] == "rfi_agent"
    assert body["project_id"] == str(project_id)
    assert body["checked"] == 2
    assert body["status"] == "proposed"
    assert body["proposal_id"] == str(proposal_id)
    assert [i["rfi_id"] for i in body["items"]] == [str(rfi.id)]
    assert "Просрочка" in body["items"][0]["basis"]
    assert "escalated" in body["items"][0]["consequence"]
    # Устаревшие поля оставлены для совместимости формы — всегда пусты.
    assert body["escalated"] == []
    assert body["failed"] == []
    assert body["log_id"] is not None
    # Запуск от имени пользователя-инициатора
    assert mock_service.run.call_args.kwargs["actor_user_id"] == user.id


@pytest.mark.asyncio
async def test_run_domain_error_400(client, mock_service):
    """POST /run — ValueError домена → 400."""
    mock_service.run.side_effect = ValueError("Действие вне границ")

    response = await client.post(f"/api/agents/rfi/run?project_id={uuid4()}")

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_run_conflict_409(client, mock_service):
    """POST /run — IntegrityError → 409."""
    mock_service.run.side_effect = IntegrityError("insert", {}, Exception())

    response = await client.post(f"/api/agents/rfi/run?project_id={uuid4()}")

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_run_without_project_422(client, mock_service):
    """POST /run без project_id — 422 (project_id обязателен)."""
    response = await client.post("/api/agents/rfi/run")

    assert response.status_code == 422


# ---------- GET /api/agents/rfi/overdue ----------


@pytest.mark.asyncio
async def test_overdue_returns_projection(client, mock_service):
    """GET /overdue — 200, проекция: id, title, срок, состояние."""
    project_id = uuid4()
    mock_service.list_overdue.return_value = [
        _make_task(project_id=project_id, state=RfiState.OPEN)
    ]

    response = await client.get(
        f"/api/agents/rfi/overdue?project_id={project_id}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert set(body[0]) == {
        "id",
        "project_id",
        "title",
        "rfi_due_date",
        "rfi_state",
    }
    assert body[0]["rfi_state"] == "open"
    mock_service.list_overdue.assert_awaited_once_with(project_id)


@pytest.mark.asyncio
async def test_overdue_domain_error_400(client, mock_service):
    """GET /overdue — ValueError → 400."""
    mock_service.list_overdue.side_effect = ValueError("Проект не найден")

    response = await client.get(f"/api/agents/rfi/overdue?project_id={uuid4()}")

    assert response.status_code == 400


# ---------- GET /api/agents/rfi/log ----------


@pytest.mark.asyncio
async def test_log_returns_entries(client, mock_service):
    """GET /log — 200, журнал с фильтром проекта и лимитом."""
    from backend.src.domain.entities.agent_log import AgentLogEntry

    project_id = uuid4()
    mock_service.list_log.return_value = [
        AgentLogEntry(
            action="run",
            agent_name="rfi_agent",
            project_id=project_id,
            entity_type="project",
            entity_id=project_id,
            result="success",
            evidence={"checked": 1, "escalated": 1, "failed": 0},
            created_at=datetime.now(UTC),
        )
    ]

    response = await client.get(
        f"/api/agents/rfi/log?project_id={project_id}&limit=5"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body[0]["action"] == "run"
    assert body[0]["agent_name"] == "rfi_agent"
    assert body[0]["result"] == "success"
    assert body[0]["evidence"]["escalated"] == 1
    mock_service.list_log.assert_awaited_once_with(
        project_id=project_id, organization_id=None, limit=5
    )


@pytest.mark.asyncio
async def test_log_without_project_id(client, mock_service):
    """GET /log без project_id — журнал своей организации (G-B07), limit 50."""
    mock_service.list_log.return_value = []

    response = await client.get("/api/agents/rfi/log")

    assert response.status_code == 200
    assert response.json() == []
    mock_service.list_log.assert_awaited_once_with(
        project_id=None, organization_id=DEFAULT_ORG, limit=50
    )


@pytest.mark.asyncio
async def test_log_invalid_limit_422(client, mock_service):
    """GET /log с limit вне диапазона — 422."""
    response = await client.get("/api/agents/rfi/log?limit=0")

    assert response.status_code == 422


# ---------- периметр: без токена ----------


@pytest.mark.asyncio
async def test_all_agent_routes_require_token(no_auth_client):
    """Без Bearer-токена все роуты агента RFI — 401."""
    project_id = uuid4()
    requests = [
        ("POST", f"/api/agents/rfi/run?project_id={project_id}", None),
        ("GET", f"/api/agents/rfi/overdue?project_id={project_id}", None),
        ("GET", "/api/agents/rfi/log", None),
    ]

    for method, url, payload in requests:
        response = await no_auth_client.request(method, url, json=payload)
        assert response.status_code == 401, (
            f"{method} {url} -> {response.status_code}"
        )


# ---------- изоляция периметра агента (долг №1, батч 4) ----------


def test_guard_is_not_stubbed(mock_service):
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то вернёт подмену гварда в `dependency_overrides`
    или снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
    докажут.
    """
    app = _app(service=mock_service)

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    router_guards = {item.dependency for item in agents_router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер агента потерял гвард изоляции: изоляционные кейсы модуля "
        "перестанут что-либо доказывать"
    )


@pytest.mark.asyncio
async def test_foreign_project_agent_routes_404(mock_service):
    """Чужой проект-периметр — 404 гварда на всех трёх роутах агента.

    Сервис-мок отдаёт успешные ответы, поэтому при снятой защите кейс
    получает 200 и падает — он измеряет именно отказ гварда.
    """
    actor = User(
        id=uuid4(), name="member", role=UserRole.GIP, organization_id=DEFAULT_ORG
    )
    own_project_id = uuid4()
    foreign_project_id = uuid4()
    mock_service.run.return_value = RfiAgentRunResult(
        project_id=foreign_project_id,
        checked=0,
        proposal_id=None,
        items=(),
        status="empty",
        log_id=uuid4(),
    )
    mock_service.list_overdue.return_value = []
    mock_service.list_log.return_value = []
    app = _app(service=mock_service, actor=actor, member_scope=own_project_id)

    for method, path, _ in AGENT_PROJECT_PATHS:
        response = await _request(
            app, method, path.format(foreign_project_id)
        )
        assert response.status_code == 404, (method, response.text)
        assert response.json()["detail"] == NOT_FOUND_DETAIL, method


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,expected", AGENT_PROJECT_PATHS)
async def test_member_project_agent_routes_allowed(
    method, path, expected, mock_service
):
    """Парный кейс: участник проекта проходит те же роуты агента."""
    actor = User(
        id=uuid4(), name="member", role=UserRole.GIP, organization_id=DEFAULT_ORG
    )
    project_id = uuid4()
    mock_service.run.return_value = RfiAgentRunResult(
        project_id=project_id,
        checked=0,
        proposal_id=None,
        items=(),
        status="empty",
        log_id=uuid4(),
    )
    mock_service.list_overdue.return_value = []
    mock_service.list_log.return_value = []
    app = _app(service=mock_service, actor=actor, member_scope=project_id)

    response = await _request(app, method, path.format(project_id))

    assert response.status_code == expected, (method, response.text)


@pytest.mark.asyncio
async def test_global_log_requires_permission(mock_service):
    """Журнал без project_id — не изоляция проекта, а глобальное чтение.

    Ветка гварда `READ_GLOBAL_JOURNALS` решает по матрице прав: наблюдателю
    отказ (403) приходит от гварда, а не от отсутствия проекта. Поэтому пары
    «участник / чужой» у этого роута нет — fail-open здесь по устройству.
    """
    actor = User(
        id=uuid4(),
        name="observer",
        role=UserRole.OBSERVER,
        organization_id=DEFAULT_ORG,
    )
    mock_service.list_log.return_value = []
    app = _app(service=mock_service, actor=actor)

    response = await _request(app, "GET", "/api/agents/rfi/log")

    assert response.status_code == 403, response.text
    mock_service.list_log.assert_not_awaited()
