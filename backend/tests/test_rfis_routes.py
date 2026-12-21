"""Тесты роутов RFI (16 бизнес-кейсов + 3 изоляционных + дедупликация).

Используем httpx.AsyncClient + AsyncFixtures для обхода проблемы
FastAPI 0.143.x + TestClient (middleware не инициализирует AsyncExitStack).

Долг №1, батч 6 (ветка `fix/gip-isolation-batch6`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард: `project_repo`, `project_member_repo` (общие фейки из
`auth_test_utils`) и `task_repo` (RFI — это `Task` с `is_rfi=true`, гвард
читает `project_id` у задачи). Отказ изоляции проверяется парными кейсами
(«участник → 200/201/204» и «чужой → 404 с телом `NOT_FOUND_DETAIL`») плюс
мета-тестом «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки гварда отдают
**существующий** RFI (сервис готов вернуть его же), поэтому единственный
источник 404 в негативном кейсе — решение политики доступа, а не «строки
нет» (мутации M1/M2 в записке `_analysis/gip_debt1_batch6.md`).
"""

from datetime import UTC, date, datetime, timedelta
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
    get_rfi_proposal_service,
    get_rfi_service,
)
from backend.src.adapters.api.routes.rfis import router as rfis_router
from backend.src.application.dto.rfi import RfiProposal
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    GoalState,
    RfiState,
    TaskStatus,
    UserRole,
    VerificationStatus,
)
from backend.tests.auth_test_utils import (
    PERMISSIVE_MEMBERSHIP,
    TEST_USER,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)


def _make_task(
    id: UUID = None,
    project_id: UUID = None,
    title: str = "RFI Test",
    status: TaskStatus = TaskStatus.NOT_STARTED,
    is_rfi: bool = True,
    rfi_state: RfiState = None,
    rfi_cause_decision_id: UUID = None,
    rfi_cause_goal_id: UUID = None,
    rfi_due_date: date = None,
    deadline: date = None,
    assignee_id: UUID = None,
    is_complex: bool = False,
    description: str = None,
    premise_ids: list = None,
    sort_order: int = 0,
    source: str = "manual",
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок Task dataclass-like object."""
    return Task(
        id=id or uuid4(),
        project_id=project_id or uuid4(),
        title=title,
        description=description,
        status=status,
        is_rfi=is_rfi,
        rfi_state=rfi_state,
        rfi_cause_decision_id=rfi_cause_decision_id,
        rfi_cause_goal_id=rfi_cause_goal_id,
        rfi_due_date=rfi_due_date,
        deadline=deadline,
        assignee_id=assignee_id,
        is_complex=is_complex,
        premise_ids=premise_ids or [],
        sort_order=sort_order,
        source=source,
        created_at=created_at or datetime.now(UTC),
        updated_at=updated_at or datetime.now(UTC),
    )


def _make_proposal(
    id: UUID = None,
    action: str = "create",
    rule: str = "decision_без_ид",
    formulation: str = "Test formulation",
    rationale: str = None,
    reason_decision_id: UUID = None,
    reason_goal_id: UUID = None,
    existing_rfi_id: UUID = None,
    rfi_due_date: date = None,
):
    """Создать мок RfiProposal."""
    return RfiProposal(
        id=id or uuid4(),
        action=action,
        rule=rule,
        formulation=formulation,
        rationale=rationale,
        reason_decision_id=reason_decision_id,
        reason_goal_id=reason_goal_id,
        existing_rfi_id=existing_rfi_id,
        rfi_due_date=rfi_due_date,
    )


class _GuardRepos:
    """Репозитории, которые читает живой гвард: RFI (это `Task`) существует.

    Фейк намеренно не зависит от запрошенного id: гвард идёт по цепочке
    `rfi_id` → `task.project_id`, и 404 в негативном кейсе обязан приходить от
    политики доступа (`domain/services/project_access.py`), а не от
    отсутствующей строки.
    """

    def __init__(self) -> None:
        self.project_id = uuid4()
        self.task = _make_task(
            project_id=self.project_id,
            rfi_state=RfiState.OPEN,
            title="RFI доступного проекта",
        )

    def task_repo(self) -> AsyncMock:
        return AsyncMock(get_by_id=AsyncMock(return_value=self.task))


def _goal_stub(goal: Goal | None) -> AsyncMock:
    """Мок `GoalRepository` для перепроверки основания на подтверждении.

    Роут `from-proposal` читает цель, чтобы не создать RFI по устаревшему
    предложению (И-1): важен только ответ `get_by_id`.
    """
    return AsyncMock(get_by_id=AsyncMock(return_value=goal))


def _fresh_no_data_goal(project_id: UUID) -> Goal:
    """Активная цель с последним сохранённым вердиктом `no_data`."""
    return Goal(
        project_id=project_id,
        formulation="Разработать раздел ВК",
        verification_status=VerificationStatus.NO_DATA,
    )


def _app(
    service: AsyncMock,
    proposal_service: AsyncMock,
    *,
    actor: User | None = None,
    member_scope=PERMISSIVE_MEMBERSHIP,
    guard: _GuardRepos | None = None,
    goal: Goal | None = None,
    goal_provided: bool = False,
) -> FastAPI:
    """Приложение RFI с **живым** гвардом изоляции."""
    guard = guard or _GuardRepos()
    app = FastAPI()
    app.include_router(rfis_router)

    app.dependency_overrides[get_current_user] = lambda: actor or TEST_USER
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_task_repo] = guard.task_repo

    app.dependency_overrides[get_rfi_service] = lambda: service
    app.dependency_overrides[get_rfi_proposal_service] = lambda: proposal_service
    # По умолчанию — «свежая» цель: старые кейсы подтверждения остаются
    # валидными; негативные кейсы И-1 передают свою цель явно.
    app.dependency_overrides[deps.get_goal_repo] = lambda: _goal_stub(
        goal if goal_provided else _fresh_no_data_goal(uuid4())
    )
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestRfisRoutes:
    """Тесты роутов RFI."""

    @pytest.fixture
    async def mock_rfi_service(self):
        """Мокированный RfiService."""
        service = AsyncMock()
        service.create = AsyncMock()
        service.list_by_project = AsyncMock()
        service.get = AsyncMock()
        service.update = AsyncMock()
        service.delete = AsyncMock()
        service.escalate = AsyncMock()
        service.escalate_manual = AsyncMock()
        return service

    @pytest.fixture
    async def mock_proposal_service(self):
        """Мокированный RfiProposalService."""
        service = AsyncMock()
        service.propose_rfis = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_rfi_service, mock_proposal_service):
        """Создаём AsyncClient с моками зависимостей и живым гвардом."""
        app = _app(mock_rfi_service, mock_proposal_service)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        app.dependency_overrides.clear()

    # --- #1 GET /proposals ---

    async def test_get_proposals(self, client, mock_proposal_service):
        """GET /projects/{id}/rfis/proposals — 200, список RfiProposal с id."""
        project_id = uuid4()
        proposal = _make_proposal(
            id=uuid4(),
            action="create",
            rule="decision_без_ид",
            formulation="Запросить ИД для решения",
        )
        mock_proposal_service.propose_rfis.return_value = [proposal]

        response = await client.get(f"/api/projects/{project_id}/rfis/proposals")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["action"] == "create"
        assert data[0]["id"] is not None  # uuid5 из сервиса

    # --- #2 POST /from-proposal ---

    async def test_from_proposal_create(self, client, mock_rfi_service):
        """POST /from-proposal — 201, маппинг formulation→title, rationale→description."""
        project_id = uuid4()
        created = _make_task(
            id=uuid4(),
            project_id=project_id,
            title="Запросить ИД для решения X",
        )
        mock_rfi_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/rfis/from-proposal",
            json={
                "formulation": "Запросить ИД для решения X",
                "rationale": "Не хватает исходных данных",
                "rfi_cause_decision_id": str(uuid4()),
                "rfi_due_date": "2026-11-07",
                "rfi_state": "open",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Запросить ИД для решения X"
        # Проверка маппинга в мок-вызов
        mock_rfi_service.create.assert_called_once()
        call_kwargs = mock_rfi_service.create.call_args
        assert call_kwargs.kwargs["title"] == "Запросить ИД для решения X"
        assert call_kwargs.kwargs["description"] == "Не хватает исходных данных"

    async def test_from_proposal_create_with_goal_cause(
        self, client, mock_rfi_service
    ):
        """POST /from-proposal — причина-цель («когда данных нет») доходит до сервиса."""
        project_id = uuid4()
        goal_id = uuid4()
        mock_rfi_service.create.return_value = _make_task(
            id=uuid4(),
            project_id=project_id,
            title="Запросить ИД для цели X",
            rfi_cause_goal_id=goal_id,
        )

        response = await client.post(
            f"/api/projects/{project_id}/rfis/from-proposal",
            json={
                "formulation": "Запросить ИД для цели X",
                "rationale": "Валидатор: no_data",
                "rfi_cause_goal_id": str(goal_id),
                "rfi_due_date": "2026-11-07",
            },
        )

        assert response.status_code == 201
        call_kwargs = mock_rfi_service.create.call_args.kwargs
        assert call_kwargs["rfi_cause_goal_id"] == goal_id
        assert call_kwargs["rfi_cause_decision_id"] is None
        assert call_kwargs["description"] == "Валидатор: no_data"

    # --- И-1 аудита: перепроверка основания по причине-цели на подтверждении ---

    async def _post_from_proposal_with_goal(
        self, mock_rfi_service, mock_proposal_service, goal, project_id
    ):
        """POST /from-proposal с причиной-целью при заданном ответе GoalRepo."""
        app = _app(
            mock_rfi_service,
            mock_proposal_service,
            goal=goal,
            goal_provided=True,
        )
        async with _client(app) as client:
            return await client.post(
                f"/api/projects/{project_id}/rfis/from-proposal",
                json={
                    "formulation": "Запросить ИД для цели X",
                    "rationale": "По последнему сохранённому вердикту: no_data",
                    "rfi_cause_goal_id": str(uuid4()),
                    "rfi_due_date": "2026-11-07",
                },
            )

    async def test_from_proposal_rejects_goal_with_new_verdict(
        self, mock_rfi_service, mock_proposal_service
    ):
        """409: цель получила вердикт `confirmed` — RFI не создаётся (И-1).

        Без перепроверки на подтверждении этот тест создаёт RFI (201),
        хотя основание «нет данных» уже отпало.
        """
        project_id = uuid4()
        goal = Goal(
            project_id=project_id,
            formulation="Разработать раздел ВК",
            state=GoalState.IN_PROGRESS,
            verification_status=VerificationStatus.CONFIRMED,
        )

        response = await self._post_from_proposal_with_goal(
            mock_rfi_service, mock_proposal_service, goal, project_id
        )

        assert response.status_code == 409
        assert "confirmed" in response.json()["detail"]
        mock_rfi_service.create.assert_not_called()

    async def test_from_proposal_rejects_cancelled_goal(
        self, mock_rfi_service, mock_proposal_service
    ):
        """409: цель отменена между показом и кликом — RFI не создаётся."""
        project_id = uuid4()
        goal = Goal(
            project_id=project_id,
            formulation="Разработать раздел ВК",
            state=GoalState.CANCELLED,
            verification_status=VerificationStatus.NO_DATA,
        )

        response = await self._post_from_proposal_with_goal(
            mock_rfi_service, mock_proposal_service, goal, project_id
        )

        assert response.status_code == 409
        assert "cancelled" in response.json()["detail"]
        mock_rfi_service.create.assert_not_called()

    async def test_from_proposal_rejects_achieved_goal(
        self, mock_rfi_service, mock_proposal_service
    ):
        """409: цель достигнута — по закрытой цели RFI не предлагается (И-3)."""
        project_id = uuid4()
        goal = Goal(
            project_id=project_id,
            formulation="Разработать раздел ВК",
            state=GoalState.ACHIEVED,
            verification_status=VerificationStatus.NO_DATA,
        )

        response = await self._post_from_proposal_with_goal(
            mock_rfi_service, mock_proposal_service, goal, project_id
        )

        assert response.status_code == 409
        assert "achieved" in response.json()["detail"]
        mock_rfi_service.create.assert_not_called()

    async def test_from_proposal_rejects_missing_goal(
        self, mock_rfi_service, mock_proposal_service
    ):
        """409: цели уже нет — предложение устарело, RFI не создаётся."""
        response = await self._post_from_proposal_with_goal(
            mock_rfi_service, mock_proposal_service, None, uuid4()
        )

        assert response.status_code == 409
        assert "не найдена" in response.json()["detail"]
        mock_rfi_service.create.assert_not_called()

    async def test_from_proposal_rejects_both_causes(
        self, client, mock_rfi_service
    ):
        """POST /from-proposal — 422, обе причины сразу (домен: ровно одна)."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/rfis/from-proposal",
            json={
                "formulation": "Двойная причина",
                "rfi_cause_decision_id": str(uuid4()),
                "rfi_cause_goal_id": str(uuid4()),
                "rfi_due_date": "2026-11-07",
            },
        )

        assert response.status_code == 422
        mock_rfi_service.create.assert_not_called()

    async def test_from_proposal_rejects_no_cause(
        self, client, mock_rfi_service
    ):
        """POST /from-proposal — 422, ни одной причины."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/rfis/from-proposal",
            json={
                "formulation": "Без причины",
                "rfi_due_date": "2026-11-07",
            },
        )

        assert response.status_code == 422
        mock_rfi_service.create.assert_not_called()

    # --- #3 GET /projects/{id}/rfis ---

    async def test_list_rfis(self, client, mock_rfi_service):
        """GET /projects/{id}/rfis — 200, список RfiRead."""
        project_id = uuid4()
        task = _make_task(
            id=uuid4(),
            project_id=project_id,
            rfi_state=RfiState.OPEN,
            title="RFI Test",
        )
        mock_rfi_service.list_by_project.return_value = [task]

        response = await client.get(f"/api/projects/{project_id}/rfis")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["title"] == "RFI Test"

    # --- #4 POST /projects/{id}/rfis ---

    async def test_create_rfi(self, client, mock_rfi_service):
        """POST /projects/{id}/rfis — 201, создаёт RFI."""
        project_id = uuid4()
        created = _make_task(
            id=uuid4(),
            project_id=project_id,
            rfi_state=RfiState.OPEN,
            title="Новый RFI",
        )
        mock_rfi_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/rfis",
            json={
                "title": "Новый RFI",
                "rfi_cause_decision_id": str(uuid4()),
                "rfi_due_date": "2026-11-07",
                "rfi_state": "open",
                "deadline": None,
                "assignee_id": None,
                "is_complex": False,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Новый RFI"

    # --- #5 POST /projects/{id}/rfis — 400 XOR ---

    async def test_create_rfi_xor_both_null(self, client, mock_rfi_service):
        """POST /projects/{id}/rfis — 400, обе причины NULL."""
        project_id = uuid4()
        mock_rfi_service.create.side_effect = ValueError(
            "Ровно одна причина обязательна: rfi_cause_decision_id XOR rfi_cause_goal_id"
        )

        response = await client.post(
            f"/api/projects/{project_id}/rfis",
            json={
                "title": "Новый RFI",
                "rfi_cause_decision_id": None,
                "rfi_cause_goal_id": None,
                "rfi_due_date": None,
                "rfi_state": "open",
                "deadline": None,
                "assignee_id": None,
                "is_complex": False,
            },
        )

        assert response.status_code == 400

    # --- #6 GET /rfis/{id} ---

    async def test_get_rfi(self, client, mock_rfi_service):
        """GET /rfis/{id} — 200, RFI по ID."""
        task_id = uuid4()
        task = _make_task(id=task_id, rfi_state=RfiState.OPEN)
        mock_rfi_service.get.return_value = task

        response = await client.get(f"/api/rfis/{task_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(task_id)

    # --- #7 GET /rfis/{id} — 404 ---

    async def test_get_rfi_not_found(self, client, mock_rfi_service):
        """GET /rfis/{id} — 404.

        Гвард видит свой существующий RFI, поэтому этот 404 — собственный ответ
        роута, а не отказ изоляции: тело отличается от `NOT_FOUND_DETAIL`.
        """
        task_id = uuid4()
        mock_rfi_service.get.return_value = None

        response = await client.get(f"/api/rfis/{task_id}")

        assert response.status_code == 404
        assert response.json()["detail"] != NOT_FOUND_DETAIL

    # --- #8 PATCH /rfis/{id} ---

    async def test_update_rfi(self, client, mock_rfi_service):
        """PATCH /rfis/{id} — 200, обновляет RFI."""
        task_id = uuid4()
        updated = _make_task(id=task_id, title="Обновлённый RFI", rfi_state=RfiState.SENT)
        mock_rfi_service.update.return_value = updated

        response = await client.patch(
            f"/api/rfis/{task_id}",
            json={"title": "Обновлённый RFI", "rfi_state": "sent"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Обновлённый RFI"

    # --- #9 PATCH /rfis/{id} — 400 XOR ---

    async def test_update_rfi_xor_both_set(self, client, mock_rfi_service):
        """PATCH /rfis/{id} — 400, XOR ревалидация (обе причины)."""
        task_id = uuid4()
        mock_rfi_service.update.side_effect = ValueError(
            "Ровно одна причина обязательна: rfi_cause_decision_id XOR rfi_cause_goal_id"
        )

        response = await client.patch(
            f"/api/rfis/{task_id}",
            json={
                "rfi_cause_decision_id": str(uuid4()),
                "rfi_cause_goal_id": str(uuid4()),
            },
        )

        assert response.status_code == 400

    # --- #10 DELETE /rfis/{id} ---

    async def test_delete_rfi(self, client, mock_rfi_service):
        """DELETE /rfis/{id} — 204."""
        task_id = uuid4()

        response = await client.delete(f"/api/rfis/{task_id}")

        assert response.status_code == 204

    # --- #11 POST /rfis/{id}/escalate ---

    async def test_escalate_rfi(self, client, mock_rfi_service):
        """POST /rfis/{id}/escalate — 200, rfi_state == 'escalated'."""
        task_id = uuid4()
        escalated = _make_task(
            id=task_id,
            rfi_state=RfiState.ESCALATED,
        )
        mock_rfi_service.escalate_manual.return_value = escalated

        response = await client.post(f"/api/rfis/{task_id}/escalate")

        assert response.status_code == 200
        data = response.json()
        assert data["rfi_state"] == "escalated"
        mock_rfi_service.escalate_manual.assert_awaited_once()
        assert mock_rfi_service.escalate_manual.call_args.args[0] == task_id
        assert mock_rfi_service.escalate_manual.call_args.kwargs["reason"] is None
        mock_rfi_service.escalate.assert_not_awaited()

    async def test_escalate_rfi_with_reason_passed(
        self, client, mock_rfi_service
    ):
        """POST /rfis/{id}/escalate: необязательная причина доходит до сервиса."""
        task_id = uuid4()
        mock_rfi_service.escalate_manual.return_value = _make_task(
            id=task_id, rfi_state=RfiState.ESCALATED
        )

        response = await client.post(
            f"/api/rfis/{task_id}/escalate",
            json={"reason": "Просрочка по КР"},
        )

        assert response.status_code == 200
        kwargs = mock_rfi_service.escalate_manual.call_args.kwargs
        assert kwargs["reason"] == "Просрочка по КР"
        assert kwargs["actor"].role.value == "ADMIN"

    # --- #12 POST /rfis/{id}/escalate — 400 ---

    async def test_escalate_rfi_not_found(self, client, mock_rfi_service):
        """POST /rfis/{id}/escalate — 400, RFI не найден."""
        task_id = uuid4()
        mock_rfi_service.escalate_manual.side_effect = ValueError(
            f"RFI {task_id} не найден"
        )

        response = await client.post(f"/api/rfis/{task_id}/escalate")

        assert response.status_code == 400

    # --- #13 POST /projects/{id}/rfis — 422 ---

    async def test_create_rfi_invalid_dto(self, client, mock_rfi_service):
        """POST /projects/{id}/rfis — 422, невалидный DTO."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/rfis",
            json={
                "title": "",  # min_length=1
                "rfi_cause_decision_id": str(uuid4()),
                "rfi_due_date": None,
                "rfi_state": "open",
                "deadline": None,
                "assignee_id": None,
                "is_complex": False,
            },
        )

        assert response.status_code == 422

    # --- #14 PATCH /rfis/{id} — 404 ---

    async def test_update_rfi_not_found(self, client, mock_rfi_service):
        """PATCH /rfis/{id} — 404, не найден."""
        task_id = uuid4()
        mock_rfi_service.update.return_value = None

        response = await client.patch(
            f"/api/rfis/{task_id}",
            json={"title": "Новый заголовок"},
        )

        assert response.status_code == 404

    # --- #15 RfiRead.description ---

    async def test_get_rfi_includes_description(self, client, mock_rfi_service):
        """GET /rfis/{id} — 200, RfiRead содержит description (обоснование)."""
        task_id = uuid4()
        task = _make_task(
            id=task_id,
            rfi_state=RfiState.OPEN,
            description="Не хватает ИД по нагрузкам на ВК",
        )
        mock_rfi_service.get.return_value = task

        response = await client.get(f"/api/rfis/{task_id}")

        assert response.status_code == 200
        assert (
            response.json()["description"]
            == "Не хватает ИД по нагрузкам на ВК"
        )

    async def test_list_rfis_includes_description(self, client, mock_rfi_service):
        """GET /projects/{id}/rfis — 200, description в списке."""
        project_id = uuid4()
        task = _make_task(
            id=uuid4(),
            project_id=project_id,
            rfi_state=RfiState.OPEN,
            description="Обоснование RFI",
        )
        mock_rfi_service.list_by_project.return_value = [task]

        response = await client.get(f"/api/projects/{project_id}/rfis")

        assert response.status_code == 200
        assert response.json()[0]["description"] == "Обоснование RFI"

    async def test_get_rfi_description_null_for_legacy(self, client, mock_rfi_service):
        """GET /rfis/{id} — старый RFI без обоснования → description = null."""
        task_id = uuid4()
        mock_rfi_service.get.return_value = _make_task(id=task_id, rfi_state=RfiState.OPEN)

        response = await client.get(f"/api/rfis/{task_id}")

        assert response.status_code == 200
        assert response.json()["description"] is None


# ============================================================
# Изоляция RFI по членству (долг №1, батч 6)
# ============================================================


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутера: тогда изоляционные кейсы снова ничего не докажут.
    """
    app = _app(AsyncMock(), AsyncMock())

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    router_guards = {item.dependency for item in rfis_router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер RFI потерял гвард изоляции: изоляционные кейсы модуля "
        "перестанут что-либо доказывать"
    )
    assert require_permission in router_guards, (
        "роутер RFI потерял ролевой гейт: отказ по роли больше не отличим от "
        "отказа изоляции"
    )


@pytest.mark.asyncio
async def test_foreign_rfi_resources_404():
    """Чужой проект и чужой RFI — 404 с телом гварда на всех ветках.

    Строки существуют (фейки гварда отдают RFI, сервис готов вернуть его же),
    актор — не администратор без членства, поэтому при снятой защите кейс
    получает 200/201/204 и падает: он измеряет именно отказ гварда.
    """
    guard = _GuardRepos()
    service = AsyncMock(
        get=AsyncMock(return_value=guard.task),
        list_by_project=AsyncMock(return_value=[guard.task]),
        create=AsyncMock(return_value=guard.task),
        update=AsyncMock(return_value=guard.task),
        delete=AsyncMock(return_value=None),
        escalate=AsyncMock(return_value=guard.task),
        escalate_manual=AsyncMock(return_value=guard.task),
    )
    app = _app(
        service,
        AsyncMock(),
        actor=make_actor(),
        member_scope=uuid4(),
        guard=guard,
    )

    async with _client(app) as client:
        listed = await client.get(f"/api/projects/{guard.project_id}/rfis")
        created = await client.post(
            f"/api/projects/{guard.project_id}/rfis",
            json={"title": "Чужой RFI", "rfi_cause_decision_id": str(uuid4())},
        )
        read = await client.get(f"/api/rfis/{guard.task.id}")
        updated = await client.patch(
            f"/api/rfis/{guard.task.id}",
            json={"title": "Правка чужого"},
        )
        escalated = await client.post(f"/api/rfis/{guard.task.id}/escalate")
        deleted = await client.delete(f"/api/rfis/{guard.task.id}")

    for response in (listed, created, read, updated, escalated, deleted):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_member_rfi_resources_200():
    """Участник проекта видит и меняет тот же RFI (парный позитив).

    Та же строка и те же запросы, что в `test_foreign_rfi_resources_404`,
    меняется только членство актора — иначе негатив доказывал бы лишь
    «что-то не работает».
    """
    guard = _GuardRepos()
    service = AsyncMock(
        get=AsyncMock(return_value=guard.task),
        list_by_project=AsyncMock(return_value=[guard.task]),
        create=AsyncMock(return_value=guard.task),
        update=AsyncMock(return_value=guard.task),
        delete=AsyncMock(return_value=None),
        escalate=AsyncMock(return_value=guard.task),
        escalate_manual=AsyncMock(return_value=guard.task),
    )
    app = _app(
        service,
        AsyncMock(),
        actor=make_actor(),
        member_scope=guard.project_id,
        guard=guard,
    )

    async with _client(app) as client:
        listed = await client.get(f"/api/projects/{guard.project_id}/rfis")
        created = await client.post(
            f"/api/projects/{guard.project_id}/rfis",
            json={"title": "Свой RFI", "rfi_cause_decision_id": str(uuid4())},
        )
        read = await client.get(f"/api/rfis/{guard.task.id}")
        updated = await client.patch(
            f"/api/rfis/{guard.task.id}",
            json={"title": "Правка своего"},
        )
        escalated = await client.post(f"/api/rfis/{guard.task.id}/escalate")
        deleted = await client.delete(f"/api/rfis/{guard.task.id}")

    assert listed.status_code == 200, listed.text
    assert created.status_code == 201, created.text
    assert read.status_code == 200, read.text
    assert updated.status_code == 200, updated.text
    assert escalated.status_code == 200, escalated.text
    assert deleted.status_code == 204, deleted.text


# ============================================================
# Серверная дедупликация предложений (сквозь роут, реальный сервис)
# ============================================================


class _FakeDecisionRepo:
    """Заглушка DecisionRepository для дедупликации."""

    def __init__(self, decisions):
        self._decisions = decisions

    async def list_by_project(self, project_id):
        return list(self._decisions)

    async def get_by_id(self, decision_id):
        return None


class _FakeRfiRepo:
    """Заглушка RfiRepository: RFI в памяти, мутируется тестом."""

    def __init__(self, rfis=None):
        self.rfis = list(rfis or [])

    async def list_overdue(self, today, project_id):
        return [
            r
            for r in self.rfis
            if r.rfi_due_date is not None
            and r.rfi_due_date < today
            and r.rfi_state not in (RfiState.CLOSED, RfiState.REGISTERED)
        ]

    async def list_rfis_by_project(self, project_id):
        return list(self.rfis)


class _FakeGoalRepo:
    """Заглушка GoalRepository для правила «когда данных нет»."""

    def __init__(self, goals):
        self._goals = goals

    async def list_by_project(self, project_id):
        return list(self._goals)

    async def get_by_id(self, goal_id):
        return None


def _dedup_client(decision_repo, rfi_repo, goal_repo=None):
    """App с реальным RfiProposalService поверх фейковых репозиториев.

    Гвард живой (долг №1, батч 6): актор — администратор `TEST_USER`, поэтому
    доступ к проекту решается матрицей прав, а `project_id` в пути проверяется
    изоляцией на общем фейке проекта.
    """
    from backend.src.domain.services.rfi_proposal_service import (
        RfiProposalService,
    )

    service = RfiProposalService(
        decision_repo=decision_repo,
        rfi_repo=rfi_repo,
        goal_repo=goal_repo or _FakeGoalRepo([]),
    )
    return _app(service, service)


class TestRfiProposalDedup:
    """Повторный GET /proposals после обработки — предложения нет."""

    @pytest.fixture
    async def decision(self):
        """Decision без Premise старше 5 дней."""
        from backend.src.domain.entities.decision import Decision
        from backend.src.domain.services.rfi_proposal_service import (
            DECISION_AGE_DAYS,
        )

        created = date.today() - timedelta(days=DECISION_AGE_DAYS + 1)
        decision = Decision(
            project_id=uuid4(),
            formulation="Передать расчёт ВК",
            state="plan",
            premise_ids=[],
            created_at=datetime(
                created.year, created.month, created.day, tzinfo=UTC
            ),
        )
        decision.id = uuid4()
        return decision

    async def test_proposal_disappears_after_approval(self, decision):
        """После утверждения (RFI по причине) GET /proposals пуст."""
        project_id = decision.project_id
        rfi_repo = _FakeRfiRepo()
        app = _dedup_client(_FakeDecisionRepo([decision]), rfi_repo)

        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )
            assert first.status_code == 200
            assert len(first.json()) == 1
            assert first.json()[0]["action"] == "create"

            # Утверждение предложения = созданный RFI с той же причиной
            rfi_repo.rfis.append(
                _make_task(
                    project_id=project_id,
                    rfi_state=RfiState.OPEN,
                    rfi_cause_decision_id=decision.id,
                )
            )

            second = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )

        assert second.status_code == 200
        assert second.json() == []

    async def test_escalation_proposal_disappears_after_escalation(self):
        """После эскалации RFI предложение escalate не возвращается."""
        project_id = uuid4()
        overdue = _make_task(
            project_id=project_id,
            rfi_state=RfiState.OPEN,
            rfi_due_date=date.today() - timedelta(days=3),
            title="Старый RFI",
        )
        rfi_repo = _FakeRfiRepo([overdue])
        app = _dedup_client(_FakeDecisionRepo([]), rfi_repo)

        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )
            assert first.status_code == 200
            assert [p["action"] for p in first.json()] == ["escalate"]

            overdue.rfi_state = RfiState.ESCALATED
            second = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )

        assert second.status_code == 200
        assert second.json() == []


class TestRfiProposalNoData:
    """«Когда данных нет»: предложение RFI по вердикту валидатора `no_data`."""

    async def test_no_data_goal_proposal_appears_without_creating_rfi(self):
        """Цель с no_data → предложение есть; просмотр ничего не создаёт."""
        project_id = uuid4()
        goal = Goal(
            project_id=project_id,
            formulation="Разработать раздел ВК",
            verification_status=VerificationStatus.NO_DATA,
        )
        rfi_repo = _FakeRfiRepo()
        app = _dedup_client(
            _FakeDecisionRepo([]), rfi_repo, _FakeGoalRepo([goal])
        )

        async with _client(app) as client:
            first = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )
            assert first.status_code == 200
            proposals = first.json()
            assert len(proposals) == 1
            proposal = proposals[0]
            assert proposal["action"] == "create"
            assert proposal["rule"] == "goal_без_данных"
            assert proposal["reason_goal_id"] == str(goal.id)
            assert proposal["reason_decision_id"] is None
            assert proposal["rfi_due_date"] is not None
            # Отказ = не подтвердили: RFI в БД не появился
            assert rfi_repo.rfis == []

            # Подтверждение человеком: RFI с причиной-целью
            rfi_repo.rfis.append(
                _make_task(
                    project_id=project_id,
                    rfi_state=RfiState.OPEN,
                    rfi_cause_goal_id=goal.id,
                )
            )
            second = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )

        assert second.status_code == 200
        assert second.json() == []

    async def test_goal_with_data_no_proposal(self):
        """Цель с данными (confirmed) → предложения нет."""
        project_id = uuid4()
        goal = Goal(
            project_id=project_id,
            formulation="Разработать раздел ВК",
            verification_status=VerificationStatus.CONFIRMED,
        )
        app = _dedup_client(
            _FakeDecisionRepo([]), _FakeRfiRepo(), _FakeGoalRepo([goal])
        )

        async with _client(app) as client:
            response = await client.get(
                f"/api/projects/{project_id}/rfis/proposals"
            )

        assert response.status_code == 200
        assert response.json() == []


# ============================================================
# MINOR-1: ручная эскалация — только ГИП/ADMIN, с журналом
# ============================================================


class _ManualLogRepo:
    """In-memory AgentLog: только save (его зовёт ручная эскалация)."""

    def __init__(self) -> None:
        self.saved: list = []

    async def save(self, entry):
        self.saved.append(entry)
        return entry


def _manual_escalate_harness():
    """Живой роутер + реальный RfiService поверх фейковых репозиториев."""
    from backend.src.domain.entities.decision_journal import (
        ACTION_MANUAL_ESCALATION,
    )
    from backend.src.domain.services.rfi_service import RfiService
    from backend.tests.test_rfi_agent_service import FakeJournalRepository

    guard = _GuardRepos()
    task = guard.task
    task_repo = AsyncMock()
    task_repo.get_by_id = AsyncMock(return_value=task)
    task_repo.save = AsyncMock(side_effect=lambda t: t)
    journal = FakeJournalRepository()
    log_repo = _ManualLogRepo()
    service = RfiService(
        task_repo=task_repo,
        project_repo=AsyncMock(),
        decision_repo=AsyncMock(),
        goal_repo=AsyncMock(),
        rfi_repo=AsyncMock(),
        journal_repo=journal,
        log_repo=log_repo,
    )
    return guard, task, service, journal, log_repo, ACTION_MANUAL_ESCALATION


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [UserRole.GROUP_LEAD, UserRole.ORG_HEAD])
async def test_escalate_rfi_forbidden_for_non_decider_route(role):
    """GROUP_LEAD/ORG_HEAD: 403 до сервиса; RFI не изменён, журнала нет."""
    guard, task, service, journal, log_repo, _action = (
        _manual_escalate_harness()
    )
    actor = make_actor(role)
    app = _app(
        service,
        AsyncMock(),
        actor=actor,
        member_scope=guard.project_id,
        guard=guard,
    )

    async with _client(app) as client:
        response = await client.post(
            f"/api/rfis/{task.id}/escalate",
            json={"reason": "хочу"},
        )

    assert response.status_code == 403, response.text
    assert task.rfi_state == RfiState.OPEN
    assert journal.entries == []
    assert log_repo.saved == []


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [UserRole.GIP, UserRole.ADMIN])
async def test_escalate_rfi_allowed_for_decider_and_writes_journal(role):
    """ГИП/ADMIN: 200, rfi_state=escalated, запись в decision_journal + AgentLog."""
    guard, task, service, journal, log_repo, action = (
        _manual_escalate_harness()
    )
    actor = make_actor(role)
    app = _app(
        service,
        AsyncMock(),
        actor=actor,
        member_scope=guard.project_id,
        guard=guard,
    )

    async with _client(app) as client:
        response = await client.post(
            f"/api/rfis/{task.id}/escalate",
            json={"reason": "Просрочка по КР"},
        )

    assert response.status_code == 200, response.text
    assert response.json()["rfi_state"] == "escalated"
    assert task.rfi_state == RfiState.ESCALATED
    assert len(journal.entries) == 1
    entry = journal.entries[0]
    assert entry.action == action
    assert entry.entity_id == task.id
    assert entry.actor_user_id == actor.id
    assert entry.actor_role == role.value
    assert entry.reason == "Просрочка по КР"
    assert entry.from_status == "open"
    assert entry.to_status == "escalated"
    assert len(log_repo.saved) == 1
    assert log_repo.saved[0].actor_user_id == actor.id
    assert log_repo.saved[0].action == action


@pytest.mark.asyncio
async def test_escalate_rfi_allowed_without_reason_records_manual():
    """Старый клиент без тела: 200, основание в журнале — «manual»."""
    guard, task, service, journal, log_repo, action = (
        _manual_escalate_harness()
    )
    actor = make_actor(UserRole.GIP)
    app = _app(
        service,
        AsyncMock(),
        actor=actor,
        member_scope=guard.project_id,
        guard=guard,
    )

    async with _client(app) as client:
        response = await client.post(f"/api/rfis/{task.id}/escalate")

    assert response.status_code == 200, response.text
    assert journal.entries[0].action == action
    assert journal.entries[0].reason == "manual"
    assert log_repo.saved[0].evidence["reason"] == "manual"
