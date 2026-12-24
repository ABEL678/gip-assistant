"""Тесты роутов Action (14 тестов).

Используем httpx.AsyncClient + ASGITransport для обхода проблемы
FastAPI 0.143.x + TestClient (middleware не инициализирует AsyncExitStack).

Долг №1, батч 4 (ветка `fix/gip-isolation-batch4`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены все три ветки гварда,
которые встречаются в маршрутах модуля: `project_id` (список и создание
действия проекта), `task_id` (действия задачи) и `action_id` (действие по id,
правка, удаление). Отказ изоляции проверяется парными кейсами («участник →
200/201/204» и «чужой → 404 с телом `NOT_FOUND_DETAIL`»), плюс мета-тест
«гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки репозиториев отдают
**существующие** строки, поэтому единственный источник 404 в негативном кейсе
— решение политики доступа, а не «объекта нет» (мутации M1/M2 в записке
`_analysis/gip_debt1_batch4.md`).
"""

from datetime import UTC, date, datetime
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
    get_action_service,
    get_current_user,
)
from backend.src.adapters.api.routes.actions import router as actions_router
from backend.src.domain.entities.action import Action
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ActionState,
    ProjectMemberRole,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]` пропускает его и на чтение, и на запись,
# поэтому 404 в негативном кейсе приходит именно от гварда изоляции, а не от
# ролевого гейта.
ACTOR_ROLE = UserRole.GIP

#: «Членство в любом проекте» — фейк для бизнес-кейсов модуля: они проверяют
#: форму ответа, а не изоляцию. Изоляционные кейсы обязаны передавать
#: конкретный id проекта, иначе негатив ничего не доказывает.
_PERMISSIVE = object()

#: (метод, JSON-тело, ожидаемый код для участника) — операции над действием
#: (ветка гварда `action_id`).
ACTION_OPERATIONS = [
    ("GET", None, 200),
    ("PATCH", {"formulation": "Обновлённое действие"}, 200),
    ("DELETE", None, 204),
]

#: Те же операции в разрезе проекта (ветка гварда `project_id`).
PROJECT_ACTION_OPERATIONS = [
    ("GET", None, 200),
    ("POST", {"formulation": "Новое действие", "state": "in_progress"}, 201),
]

#: Действия задачи (ветка гварда `task_id`).
TASK_ACTION_OPERATIONS = [
    ("GET", None, 200),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_action(
    id: UUID = None,
    project_id: UUID = None,
    formulation: str = "Тестовое действие",
    task_id: UUID = None,
    measurable_result: str = None,
    deadline: date = None,
    responsible_id: UUID = None,
    state: ActionState = ActionState.PLAN,
    created_at: datetime = None,
    updated_at: datetime = None,
) -> Action:
    """Действие как доменная сущность: роут читает её через `from_attributes`."""
    return Action(
        project_id=project_id or uuid4(),
        formulation=formulation,
        task_id=task_id,
        measurable_result=measurable_result,
        deadline=deadline,
        responsible_id=responsible_id,
        state=state,
        id=id or uuid4(),
        created_at=created_at or datetime.now(UTC),
        updated_at=updated_at or datetime.now(UTC),
    )


def _make_task(project_id: UUID = None) -> Task:
    """Задача владельца действия: гвард берёт проект из `task.project_id`."""
    return Task(
        project_id=project_id or uuid4(),
        title="Задача",
        id=uuid4(),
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
    отдавать членство на любой проект (мутация «членство всем»), обязан ронять
    негативные кейсы.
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


def _action_repo_stub(action=None) -> AsyncMock:
    """Репозиторий действия для гварда: читается `get_by_id` (`action_id`).

    `action` задан — гвард видит ровно это действие (так проверяется отказ по
    его проекту); иначе действие «существует» с запрошенным id — бизнес-кейсы
    модуля проверяют сервис, а не отсутствие строки.
    """
    if action is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=action))

    async def _get_by_id(action_id):
        return _make_action(id=action_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _task_repo_stub(task=None) -> AsyncMock:
    """Репозиторий задачи для гварда: читается `get_by_id` (`task_id`)."""
    if task is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=task))

    async def _get_by_id(task_id):
        return _make_task()

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    service,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    action=None,
    task=None,
) -> FastAPI:
    """Приложение из роутера действий с живым гвардом."""
    app = FastAPI()
    app.include_router(actions_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_action_repo] = lambda: _action_repo_stub(
        action
    )
    app.dependency_overrides[deps.get_task_repo] = lambda: _task_repo_stub(task)

    app.dependency_overrides[get_action_service] = lambda: service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


class TestActionsRoutes:
    """Тесты роутов Action."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный ActionService."""
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_project = AsyncMock()
        service.list_by_task = AsyncMock()
        service.create = AsyncMock()
        service.update = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_service):
        """AsyncClient с живым гвардом и моками сервисов."""
        app = _app(service=mock_service)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        # Очистка
        app.dependency_overrides.clear()

    async def test_list_actions(self, client, mock_service):
        """GET /api/projects/{id}/actions — список."""
        project_id = uuid4()
        action_obj = _make_action(
            id=uuid4(),
            formulation="Действие 1",
            state=ActionState.PLAN,
        )
        mock_service.list_by_project.return_value = [action_obj]

        response = await client.get(f"/api/projects/{project_id}/actions")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["formulation"] == "Действие 1"

    async def test_create_action(self, client, mock_service):
        """POST /api/projects/{id}/actions — 201, создаёт."""
        project_id = uuid4()
        created_action = _make_action(
            id=uuid4(),
            formulation="Новое действие",
            state=ActionState.IN_PROGRESS,
        )
        mock_service.create.return_value = created_action

        response = await client.post(
            f"/api/projects/{project_id}/actions",
            json={
                "formulation": "Новое действие",
                "state": "in_progress",
                "task_id": None,
                "measurable_result": None,
                "deadline": None,
                "responsible_id": None,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Новое действие"
        assert data["state"] == "in_progress"
        assert "id" in data

    async def test_get_action(self, client, mock_service):
        """GET /api/actions/{id} — 200."""
        action_id = uuid4()
        action_obj = _make_action(id=action_id, formulation="Договор")
        mock_service.get_by_id.return_value = action_obj

        response = await client.get(f"/api/actions/{action_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(action_id)

    async def test_get_action_not_found(self, client, mock_service):
        """GET /api/actions/{nonexistent} — 404 сервиса, а не гварда.

        Гвард пропускает администратора (`TEST_USER`) и видит существующее
        действие, поэтому этот 404 — собственный ответ роута на `None` из
        сервиса; отказ изоляции проверяют изоляционные кейсы ниже.
        """
        action_id = uuid4()
        mock_service.get_by_id.return_value = None

        response = await client.get(f"/api/actions/{action_id}")

        assert response.status_code == 404
        assert response.json()["detail"] != NOT_FOUND_DETAIL

    async def test_update_action(self, client, mock_service):
        """PATCH /api/actions/{id} — 200, обновляет."""
        action_id = uuid4()
        updated_action = _make_action(
            id=action_id,
            formulation="Обновлённое действие",
            state=ActionState.DONE,
        )
        mock_service.update.return_value = updated_action

        response = await client.patch(
            f"/api/actions/{action_id}",
            json={
                "formulation": "Обновлённое действие",
                "state": "done",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["formulation"] == "Обновлённое действие"
        assert data["state"] == "done"

    async def test_delete_action(self, client, mock_service):
        """DELETE /api/actions/{id} — 204."""
        action_id = uuid4()

        response = await client.delete(f"/api/actions/{action_id}")

        assert response.status_code == 204

    async def test_list_by_task(self, client, mock_service):
        """GET /api/tasks/{id}/actions — список действий задачи."""
        task_id = uuid4()
        action_obj = _make_action(
            id=uuid4(),
            formulation="Действие задачи",
            task_id=task_id,
        )
        mock_service.list_by_task.return_value = [action_obj]

        response = await client.get(f"/api/tasks/{task_id}/actions")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["formulation"] == "Действие задачи"

    # ============================================================
    # Изоляция действий по членству (долг №1, батч 4)
    # ============================================================

    def test_guard_is_not_stubbed(self, mock_service):
        """Защита от повторной тихой заглушки гварда (долг №1).

        Кейс падает, если кто-то снова наденет общий хелпер-заглушку или
        снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
        докажут.
        """
        app = _app(service=mock_service)

        assert enforce_ownership not in app.dependency_overrides
        assert require_permission not in app.dependency_overrides
        router_guards = {item.dependency for item in actions_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер действий потерял гвард изоляции: изоляционные кейсы "
            "модуля перестанут что-либо доказывать"
        )

    async def test_foreign_action_404(self, mock_service):
        """Чужое действие не видно, не правится и не удаляется: 404 гварда.

        Сервис-мок отдаёт «найденное» действие и успех правки/удаления,
        поэтому при снятой защите кейс получает 200/204 и падает — он
        измеряет именно отказ гварда, а не отсутствие строки.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        action = _make_action(project_id=uuid4())
        mock_service.get_by_id.return_value = action
        mock_service.update.return_value = action
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            action=action,
        )

        for method, body, _ in ACTION_OPERATIONS:
            response = await _request(
                app, method, f"/api/actions/{action.id}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", ACTION_OPERATIONS)
    async def test_member_action_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: участник проекта проходит те же операции."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        action = _make_action(project_id=uuid4())
        mock_service.get_by_id.return_value = action
        mock_service.update.return_value = action
        mock_service.delete.return_value = True
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=action.project_id,
            action=action,
        )

        response = await _request(
            app, method, f"/api/actions/{action.id}", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_actions_404(self, mock_service):
        """Список и создание действий чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_action(
            project_id=foreign_project_id
        )
        app = _app(
            service=mock_service, actor=actor, member_scope=own_project_id
        )

        for method, body, _ in PROJECT_ACTION_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/projects/{foreign_project_id}/actions",
                body,
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", PROJECT_ACTION_OPERATIONS)
    async def test_member_project_actions_allowed(
        self, method, body, expected, mock_service
    ):
        """Парный кейс: действия своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        mock_service.list_by_project.return_value = []
        mock_service.create.return_value = _make_action(project_id=project_id)
        app = _app(service=mock_service, actor=actor, member_scope=project_id)

        response = await _request(
            app, method, f"/api/projects/{project_id}/actions", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_task_actions_404(self, mock_service):
        """Действия задачи чужого проекта — 404 от гварда (ветка `task_id`)."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        task = _make_task(project_id=uuid4())
        mock_service.list_by_task.return_value = []
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=own_project_id,
            task=task,
        )

        response = await _request(
            app, "GET", f"/api/tasks/{task.id}/actions"
        )

        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL

    async def test_member_task_actions_allowed(self, mock_service):
        """Парный кейс: действия задачи своего проекта доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        task = _make_task(project_id=uuid4())
        mock_service.list_by_task.return_value = []
        app = _app(
            service=mock_service,
            actor=actor,
            member_scope=task.project_id,
            task=task,
        )

        response = await _request(
            app, "GET", f"/api/tasks/{task.id}/actions"
        )

        assert response.status_code == 200, response.text
