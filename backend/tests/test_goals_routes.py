"""Тесты роутов Goal (10 тестов).

Используем httpx.AsyncClient + AsyncFixtures для обхода проблемы
FastAPI 0.143.x + TestClient (middleware не инициализирует AsyncExitStack).

Пилот долга №1: гвард (`enforce_ownership`) здесь **живой**, общего хелпера
`apply_auth_overrides` в модуле нет — ни в бизнес-кейсах, ни в интеграционном
классе на живой БД. Подменены только актор, сессия и репозитории, которые
читает гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Кейсы ниже проверяют ветки гварда
`goal_id` (GET/PATCH/DELETE/validate) и `project_id` (список/создание)
парно: «участник → 200 / чужой → 404».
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
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.api.routes.goals import router as goals_router
from backend.src.application.dto.protocol_summary import ProtocolSummary
from backend.src.application.dto.similarity_link import SimilarityLink
from backend.src.application.dto.validation_result import (
    ValidationResult,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    GoalState,
    PremiseCategory,
    ProjectMemberRole,
    UserRole,
    VerificationStatus,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]`, поэтому с ролью ниже ГИП парный
# положительный кейс ловил бы 403 от ролевого гейта, а негативный — 403
# вместо 404 от гварда (риск 6 отчёта по инвентаризации).
ACTOR_ROLE = UserRole.GIP

#: (метод, суффикс пути, JSON-тело, ожидаемый код для участника) — операции
#: над целью (ветка гварда `goal_id`).
GOAL_OPERATIONS = [
    ("GET", "", None, 200),
    ("PATCH", "", {"formulation": "Обновлённая цель", "state": "in_progress"}, 200),
    ("DELETE", "", None, 204),
    ("POST", "/validate", None, 200),
]

#: Те же операции над целями проекта (ветка гварда `project_id`).
PROJECT_GOAL_OPERATIONS = [
    ("GET", "", None, 200),
    (
        "POST",
        "",
        {
            "formulation": "Новая цель",
            "premise_ids": [],
            "deadline": None,
            "responsible_id": None,
            "priority": 1,
            "state": "plan",
            "verification_status": "requires_check",
            "created_by": None,
        },
        201,
    ),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _project(project_id: UUID) -> Project:
    return Project(
        id=project_id,
        name="P",
        code="P",
        owner_user_id=uuid4(),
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

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект (мутация M3), обязан ронять негативные
    кейсы. `None` — «членства нет нигде».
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


def _goal_repo_stub(goal=None) -> AsyncMock:
    """Репозиторий цели для гварда.

    `goal` задан — гвард видит ровно эту цель (так проверяется отказ по её
    проекту); иначе цель «существует» с запрошенным id — бизнес-кейсы модуля
    проверяют сервис, а не отсутствие строки.
    """
    if goal is not None:
        return AsyncMock(get_by_id=AsyncMock(return_value=goal))

    async def _get_by_id(goal_id):
        return _make_goal(id=goal_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    goal_service,
    goal_proposal_service,
    validator_service,
    similarity_service,
    protocol_service,
    actor: User = TEST_USER,
    member_project_id: UUID | None = None,
    goal=None,
) -> FastAPI:
    """Приложение из роутера целей с живым гвардом и моками сервисов."""
    from backend.src.adapters.api.dependencies import (
        get_goal_proposal_service,
        get_goal_service,
        get_goal_validator_service,
        get_goal_validators,
        get_proposal_protocol_service,
        get_similarity_matrix_service,
    )

    app = FastAPI()
    app.include_router(goals_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_project_id)
    )
    app.dependency_overrides[deps.get_goal_repo] = lambda: _goal_repo_stub(goal)

    app.dependency_overrides[get_goal_service] = lambda: goal_service
    app.dependency_overrides[get_goal_proposal_service] = lambda: (
        goal_proposal_service
    )
    app.dependency_overrides[get_goal_validator_service] = lambda: validator_service
    app.dependency_overrides[get_similarity_matrix_service] = lambda: (
        similarity_service
    )
    app.dependency_overrides[get_proposal_protocol_service] = lambda: protocol_service
    app.dependency_overrides[get_goal_validators] = lambda: [validator_service]
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _make_goal(
    id: UUID = None,
    project_id: UUID = None,
    formulation: str = "Разработать модуль",
    premise_ids: list = None,
    deadline: date = None,
    responsible_id: UUID = None,
    priority: int = 1,
    state: GoalState = GoalState.PLAN,
    verification_status: VerificationStatus = VerificationStatus.REQUIRES_CHECK,
    created_by: UUID = None,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок goal dataclass-like object."""
    goal = AsyncMock()
    goal.id = id or uuid4()
    goal.project_id = project_id or uuid4()
    goal.formulation = formulation
    goal.premise_ids = premise_ids or []
    goal.deadline = deadline
    goal.responsible_id = responsible_id
    goal.priority = priority
    goal.state = state
    goal.verification_status = verification_status
    goal.created_by = created_by
    goal.created_at = created_at or datetime.now(UTC)
    goal.updated_at = updated_at or datetime.now(UTC)
    # След «утверждено из предложения» (G-B06): у обычной цели пуст.
    goal.source_proposal_id = None
    goal.proposal_approved_by = None
    goal.proposal_approved_at = None
    return goal


def _make_premise(
    id: UUID = None,
    project_id: UUID = None,
    category: PremiseCategory = PremiseCategory.CONTRACT,
    name: str = "Договор",
    source: str = "test",
    date_val: date = None,
    actual: bool = True,
    mandatory: bool = True,
    link: str = None,
    valid_until: date = None,
    data: dict = None,
    schema: dict = None,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок premise dataclass-like object."""
    premise = AsyncMock()
    premise.id = id or uuid4()
    premise.project_id = project_id or uuid4()
    premise.category = category
    premise.name = name
    premise.source = source
    premise.date = date_val
    premise.actual = actual
    premise.mandatory = mandatory
    premise.link = link
    premise.valid_until = valid_until
    premise.data = data or {}
    premise.schema = schema or {}
    premise.created_at = created_at or datetime.now(UTC)
    premise.updated_at = updated_at or datetime.now(UTC)
    return premise


def _make_goal_proposal(
    id: UUID = None,
    premise_id: UUID = None,
    formulation: str = "Предложенная цель",
    confidence: float = 0.8,
    created_at: datetime = None,
    rule: str = "договор_срок",
    deadline: date = None,
    priority: int = 1,
    premise_ids: list = None,
):
    """Создать мок goal proposal dataclass-like object."""
    proposal = AsyncMock()
    proposal.id = id or uuid4()
    premise = _make_premise(id=premise_id)
    premise.id = premise_id or uuid4()
    proposal.premise = premise
    proposal.formulation = formulation
    proposal.confidence = confidence
    proposal.created_at = created_at or datetime.now(UTC)
    proposal.rule = rule
    proposal.deadline = deadline
    proposal.priority = priority
    proposal.premise_ids = premise_ids or []
    proposal.verification_status = VerificationStatus.REQUIRES_CHECK
    # Статус ревью предложения (G-B06).
    proposal.status = "active"
    proposal.rejected_by = None
    proposal.rejected_at = None
    proposal.rejection_reason = None
    return proposal


class TestGoalsRoutes:
    """Тесты роутов Goal."""

    @pytest.fixture
    async def mock_goal_service(self):
        """Мокированный GoalService."""
        service = AsyncMock()
        service.get = AsyncMock()
        service.list_by_project = AsyncMock()
        service.create = AsyncMock()
        service.update = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def mock_goal_proposal_service(self):
        """Мокированный GoalProposalService."""
        service = AsyncMock()
        service.propose_goals = AsyncMock()
        return service

    @pytest.fixture
    async def mock_protocol_service(self):
        """Мокированный ProposalProtocolService."""
        service = AsyncMock()
        service.run = AsyncMock()
        return service

    @pytest.fixture
    async def mock_validator_service(self):
        """Мокированный RuleBasedGoalValidator."""
        service = AsyncMock()
        service.validate = AsyncMock()
        return service

    @pytest.fixture
    async def mock_similarity_service(self):
        """Мокированный SimilarityMatrixService."""
        service = AsyncMock()
        service.find_links = AsyncMock()
        return service

    @pytest.fixture
    async def client(
        self,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Создаём AsyncClient с моками зависимостей."""
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        # Очистка
        app.dependency_overrides.clear()

    async def test_get_goals_list(self, client, mock_goal_service):
        """GET /api/projects/{id}/goals — список."""
        project_id = uuid4()
        goal_obj = _make_goal(
            id=uuid4(),
            formulation="Разработать модуль",
            state=GoalState.PLAN,
        )
        mock_goal_service.list_by_project.return_value = [goal_obj]

        response = await client.get(f"/api/projects/{project_id}/goals")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["formulation"] == "Разработать модуль"

    async def test_create_goal(self, client, mock_goal_service):
        """POST /api/projects/{id}/goals — 201, создаёт."""
        project_id = uuid4()
        created_goal = _make_goal(
            id=uuid4(),
            formulation="Новая цель",
            state=GoalState.PLAN,
        )
        mock_goal_service.create.return_value = created_goal

        response = await client.post(
            f"/api/projects/{project_id}/goals",
            json={
                "formulation": "Новая цель",
                "premise_ids": [str(uuid4())],
                "deadline": None,
                "responsible_id": None,
                "priority": 1,
                "state": "plan",
                "verification_status": "requires_check",
                "created_by": None,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Новая цель"
        assert "id" in data

    async def test_get_goal_by_id(self, client, mock_goal_service):
        """GET /api/goals/{id} — 200."""
        goal_id = uuid4()
        goal_obj = _make_goal(id=goal_id, formulation="Цель по ID")
        mock_goal_service.get.return_value = goal_obj

        response = await client.get(f"/api/goals/{goal_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(goal_id)

    async def test_get_goal_proposals(self, client, mock_goal_proposal_service):
        """GET /api/projects/{id}/goals/proposals — список предложений."""
        project_id = uuid4()
        proposal_obj = _make_goal_proposal(
            id=uuid4(),
            formulation="Предложенная цель",
            confidence=0.85,
        )
        mock_goal_proposal_service.propose_goals.return_value = [proposal_obj]

        response = await client.get(f"/api/projects/{project_id}/goals/proposals")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["formulation"] == "Предложенная цель"

    async def test_approve_goal_proposal(self, client, mock_goal_service):
        """POST /api/projects/{id}/goals/from-proposal — 201, создаёт Goal."""
        project_id = uuid4()
        created_goal = _make_goal(
            id=uuid4(),
            formulation="Утверждённая цель",
            state=GoalState.IN_PROGRESS,
        )
        mock_goal_service.create.return_value = created_goal

        response = await client.post(
            f"/api/projects/{project_id}/goals/from-proposal",
            json={
                "formulation": "Утверждённая цель",
                "premise_ids": [str(uuid4())],
                "deadline": None,
                "priority": 1,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Утверждённая цель"

    async def test_update_goal(self, client, mock_goal_service):
        """PATCH /api/goals/{id} — 200, обновляет."""
        goal_id = uuid4()
        updated_goal = _make_goal(
            id=goal_id,
            formulation="Обновлённая цель",
            state=GoalState.IN_PROGRESS,
        )
        mock_goal_service.update.return_value = updated_goal

        response = await client.patch(
            f"/api/goals/{goal_id}",
            json={
                "formulation": "Обновлённая цель",
                "state": "in_progress",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["formulation"] == "Обновлённая цель"

    async def test_delete_goal(self, client, mock_goal_service):
        """DELETE /api/goals/{id} — 204."""
        goal_id = uuid4()

        response = await client.delete(f"/api/goals/{goal_id}")

        assert response.status_code == 204

    async def test_get_goal_not_found(self, client, mock_goal_service):
        """GET /api/goals/{nonexistent} — 404."""
        goal_id = uuid4()
        mock_goal_service.get.return_value = None

        response = await client.get(f"/api/goals/{goal_id}")

        assert response.status_code == 404

    async def test_create_goal_empty_formulation(self, client, mock_goal_service):
        """POST с пустой formulation — 422 (validation error)."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/goals",
            json={
                "formulation": "",  # пустая formulation
                "premise_ids": [],
                "deadline": None,
                "responsible_id": None,
                "priority": 1,
                "state": "plan",
                "created_by": None,
            },
        )

        # Pydantic вернёт 422 для пустой formulation (min_length validation)
        assert response.status_code == 422

    async def test_create_goal_invalid_premise_id(self, client, mock_goal_service):
        """POST с невалидным premise_id — 422 (UUID validation)."""
        project_id = uuid4()

        response = await client.post(
            f"/api/projects/{project_id}/goals",
            json={
                "formulation": "Цель с неверным ID",
                "premise_ids": ["not-a-uuid"],  # невалидный UUID
                "deadline": None,
                "responsible_id": None,
                "priority": 1,
                "state": "plan",
                "created_by": None,
            },
        )

        # Pydantic вернёт 422 для невалидного UUID
        assert response.status_code == 422

    async def test_create_goal_with_deadline(self, client, mock_goal_service):
        """POST с deadline — 201, ISO формат."""
        project_id = uuid4()
        created_goal = _make_goal(
            id=uuid4(),
            formulation="Цель со сроком",
            deadline=date(2026, 12, 31),
        )
        mock_goal_service.create.return_value = created_goal

        response = await client.post(
            f"/api/projects/{project_id}/goals",
            json={
                "formulation": "Цель со сроком",
                "premise_ids": [str(uuid4())],
                "deadline": "2026-12-31",
                "responsible_id": None,
                "priority": 2,
                "state": "plan",
                "verification_status": "requires_check",
                "created_by": None,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Цель со сроком"
        assert data["deadline"] == "2026-12-31"

    # ============================================================
    # Новые эндпоинты: validate, similarity-matrix, run-3-times
    # ============================================================

    async def test_validate_goal(self, client, mock_validator_service):
        """POST /api/goals/{id}/validate — 200, verification_status в ответе."""
        goal_id = uuid4()
        result = ValidationResult(
            goal_id=goal_id,
            verification_status=VerificationStatus.CONFIRMED,
        )
        mock_validator_service.validate.return_value = result

        response = await client.post(f"/api/goals/{goal_id}/validate")

        assert response.status_code == 200
        data = response.json()
        assert data["goal_id"] == str(goal_id)
        assert data["verification_status"] == "confirmed"

    async def test_validate_goal_not_found(self, client, mock_validator_service):
        """POST /api/goals/{nonexistent}/validate — 404."""
        goal_id = uuid4()
        mock_validator_service.validate.side_effect = ValueError("Goal not found")

        response = await client.post(f"/api/goals/{goal_id}/validate")

        assert response.status_code == 404

    async def test_similarity_matrix_empty(self, client, mock_similarity_service):
        """GET similarity-matrix — {"links": []}."""
        project_id = uuid4()
        mock_similarity_service.find_links.return_value = []

        response = await client.get(f"/api/projects/{project_id}/goals/similarity-matrix")

        assert response.status_code == 200
        assert response.json() == {"links": []}

    async def test_similarity_matrix_with_links(self, client, mock_similarity_service):
        """GET similarity-matrix — 1 связь."""
        project_id = uuid4()
        link = SimilarityLink(
            from_section="АР",
            to_section="ОВ",
            what="Отверстия под воздуховоды",
            risk="Пробивка по факту",
        )
        mock_similarity_service.find_links.return_value = [link]

        response = await client.get(f"/api/projects/{project_id}/goals/similarity-matrix")

        assert response.status_code == 200
        data = response.json()
        assert len(data["links"]) == 1
        assert data["links"][0]["from_section"] == "АР"
        assert data["links"][0]["to_section"] == "ОВ"

    async def test_run_3_times(self, client, mock_protocol_service):
        """POST run-3-times — ProtocolSummary с total > 0."""
        project_id = uuid4()
        summary = ProtocolSummary(total=3, unanimous={})
        mock_protocol_service.run.return_value = summary

        response = await client.post(f"/api/projects/{project_id}/goals/proposals/run-3-times")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3

    async def test_run_3_times_no_goals(self, client, mock_protocol_service):
        """POST run-3-times no goals — total=0."""
        project_id = uuid4()
        summary = ProtocolSummary(total=0)
        mock_protocol_service.run.return_value = summary

        response = await client.post(f"/api/projects/{project_id}/goals/proposals/run-3-times")

        assert response.status_code == 200
        assert response.json()["total"] == 0

    # ============================================================
    # Изоляция цели по членству (пилот долга №1)
    # ============================================================

    def test_guard_is_not_stubbed(
        self,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Защита от повторной тихой заглушки гварда (долг №1, п.4).

        Кейс падает, если кто-то снова наденет общий хелпер-заглушку или
        снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
        докажут.
        """
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
        )

        assert enforce_ownership not in app.dependency_overrides
        assert require_permission not in app.dependency_overrides
        router_guards = {item.dependency for item in goals_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер целей потерял гвард изоляции: изоляционные кейсы модуля "
            "перестанут что-либо доказывать"
        )

    async def test_foreign_project_goal_404(
        self,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Чужая цель не видна и не меняется: 404 с телом гварда.

        Сервисы-моки отдают «найденную» цель, поэтому при снятой или
        подменённой защите кейс получает 200/204 и падает — он измеряет
        именно отказ гварда (мутации M1–M3).
        """
        actor = User(
            id=uuid4(),
            name="member",
            role=ACTOR_ROLE,
            organization_id=DEFAULT_ORG,
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        goal = _make_goal(project_id=foreign_project_id)
        mock_goal_service.get.return_value = goal
        mock_goal_service.update.return_value = goal
        mock_validator_service.validate.return_value = ValidationResult(
            goal_id=goal.id,
            verification_status=VerificationStatus.CONFIRMED,
        )
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
            actor=actor,
            member_project_id=own_project_id,
            goal=goal,
        )

        for method, suffix, body, _ in GOAL_OPERATIONS:
            response = await _request(
                app, method, f"/api/goals/{goal.id}{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", GOAL_OPERATIONS)
    async def test_member_project_goal_allowed(
        self,
        method,
        suffix,
        body,
        expected,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Парный кейс: участник проекта проходит те же операции над целью."""
        actor = User(
            id=uuid4(),
            name="member",
            role=ACTOR_ROLE,
            organization_id=DEFAULT_ORG,
        )
        project_id = uuid4()
        goal = _make_goal(project_id=project_id)
        mock_goal_service.get.return_value = goal
        mock_goal_service.update.return_value = goal
        mock_validator_service.validate.return_value = ValidationResult(
            goal_id=goal.id,
            verification_status=VerificationStatus.CONFIRMED,
        )
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
            actor=actor,
            member_project_id=project_id,
            goal=goal,
        )

        response = await _request(app, method, f"/api/goals/{goal.id}{suffix}", body)

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_project_goals_list_and_create_404(
        self,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Список и создание целей чужого проекта — 404 от гварда."""
        actor = User(
            id=uuid4(),
            name="member",
            role=ACTOR_ROLE,
            organization_id=DEFAULT_ORG,
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        mock_goal_service.list_by_project.return_value = []
        mock_goal_service.create.return_value = _make_goal(
            project_id=foreign_project_id
        )
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
            actor=actor,
            member_project_id=own_project_id,
        )

        for method, suffix, body, _ in PROJECT_GOAL_OPERATIONS:
            response = await _request(
                app, method, f"/api/projects/{foreign_project_id}/goals{suffix}", body
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", PROJECT_GOAL_OPERATIONS)
    async def test_member_project_goals_list_and_create_allowed(
        self,
        method,
        suffix,
        body,
        expected,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Парный кейс: цели своего проекта доступны участнику."""
        actor = User(
            id=uuid4(),
            name="member",
            role=ACTOR_ROLE,
            organization_id=DEFAULT_ORG,
        )
        project_id = uuid4()
        mock_goal_service.list_by_project.return_value = []
        mock_goal_service.create.return_value = _make_goal(project_id=project_id)
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
            actor=actor,
            member_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/projects/{project_id}/goals{suffix}", body
        )

        assert response.status_code == expected, (method, response.text)

    async def test_admin_reads_foreign_goal(
        self,
        mock_goal_service,
        mock_goal_proposal_service,
        mock_validator_service,
        mock_similarity_service,
        mock_protocol_service,
    ):
        """Администратор видит чужую цель без членства (исключение политики)."""
        admin = User(id=uuid4(), name="admin", role=UserRole.ADMIN)
        goal = _make_goal(project_id=uuid4())
        mock_goal_service.get.return_value = goal
        app = _app(
            goal_service=mock_goal_service,
            goal_proposal_service=mock_goal_proposal_service,
            validator_service=mock_validator_service,
            similarity_service=mock_similarity_service,
            protocol_service=mock_protocol_service,
            actor=admin,
            goal=goal,
        )

        response = await _request(app, "GET", f"/api/goals/{goal.id}")

        assert response.status_code == 200, response.text


# ============================================================
# Интеграционные тесты с реальной БД
# ============================================================


class TestGoalPremiseIdsIntegration:
    """Интеграционные тесты: реальный FastAPI app + реальная БД.

    Гвард здесь тоже живой (пилот долга №1): актору выдаётся только
    `get_current_user`, членство в созданном проекте пишет сам `ProjectService`
    (П-1), и гвард проверяет его реальными репозиториями на той же сессии.
    """

    @pytest.fixture
    async def db_session(self):
        """Сессия с rollback-изоляцией (без COMMIT на выходе).

        Транзакция открывается неявно первым запросом и откатывается
        в finally — данные теста не попадают в БД.
        """
        from backend.src.adapters.db.session import AsyncSessionLocal

        async with AsyncSessionLocal() as session:
            try:
                yield session
            finally:
                await session.rollback()

    @pytest.fixture
    async def app(self, db_session):
        """Создаём FastAPI app с реальными зависимостями."""
        from fastapi import FastAPI

        from backend.src.adapters.api.dependencies import (
            get_db_session,
            get_goal_repo,
            get_goal_service,
            get_premise_repo,
            get_premise_service,
            get_project_repo,
        )
        from backend.src.adapters.api.routes.goals import router as goals_router
        from backend.src.adapters.api.routes.premises import router as premises_router
        from backend.src.adapters.api.routes.projects import router as projects_router
        from backend.src.adapters.db.models.organization import (
            Organization as OrganizationModel,
        )
        from backend.src.adapters.db.repositories.goal_repository import (
            SqlAlchemyGoalRepository,
        )
        from backend.src.adapters.db.repositories.premise_repository import (
            SqlAlchemyPremiseRepository,
        )
        from backend.src.adapters.db.repositories.project_repo import (
            SqlAlchemyProjectRepository,
        )
        from backend.src.adapters.db.repositories.user_repo import (
            SqlAlchemyUserRepository,
        )
        from backend.src.domain.entities.user import User
        from backend.src.domain.services.goal_service import GoalService
        from backend.src.domain.services.premise_service import PremiseService

        # Роль GIP: с R3.1 запись под ROLE_GUARD закрыта наблюдателю
        # (`domain/value_objects/permissions.py`), а тест проверяет не права,
        # а сохранение premise_ids сквозным сценарием.
        from backend.src.domain.value_objects.enums import UserRole

        # G-B07: пользователь и созданный им проект — в одной организации
        # (организация проекта берётся из актора; NULL → отказ гварда).
        org = OrganizationModel(name=f"goals-e2e-{uuid4()}")
        db_session.add(org)
        await db_session.flush()
        auth_user = await SqlAlchemyUserRepository(db_session).save(
            User(
                name="Test",
                email="goals-e2e@example.com",
                role=UserRole.GIP,
                organization_id=org.id,
            )
        )

        app = FastAPI()
        app.include_router(projects_router)
        app.include_router(premises_router)
        app.include_router(goals_router)
        # Гвард живой: подменяется только актор.
        app.dependency_overrides[get_current_user] = lambda: auth_user

        # Переопределяем сессию на нашу тестовую
        async def _get_db():
            yield db_session

        app.dependency_overrides[get_db_session] = _get_db
        app.dependency_overrides[get_project_repo] = lambda: SqlAlchemyProjectRepository(db_session)
        app.dependency_overrides[get_premise_repo] = lambda: SqlAlchemyPremiseRepository(db_session)
        app.dependency_overrides[get_goal_repo] = lambda: SqlAlchemyGoalRepository(db_session)
        app.dependency_overrides[get_premise_service] = lambda: PremiseService(
            repo=SqlAlchemyPremiseRepository(db_session)
        )
        app.dependency_overrides[get_goal_service] = lambda: GoalService(
            repo=SqlAlchemyGoalRepository(db_session),
            premise_repo=SqlAlchemyPremiseRepository(db_session),
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

    async def test_goal_premise_ids_persist_end_to_end(self, app: AsyncClient):
        """Создать project → premise → goal.
        PATCH {premise_ids: [id]} → GET → [id].
        PATCH {premise_ids: []} → GET → [].
        PATCH {premise_ids: [другой]} → GET → [другой]."""
        # 1. Создаём проект
        resp = await app.post(
            "/api/projects",
            json={"name": "Test Project", "code": "TEST-001"},
        )
        assert resp.status_code == 201
        project_data = resp.json()
        project_id = UUID(project_data["id"])

        # 2. Создаём первую вводную
        premise1_id = uuid4()
        resp = await app.post(
            f"/api/projects/{project_id}/premises",
            json={
                "category": "contract",
                "name": "Первая вводная",
                "source": "test",
                "date": None,
                "actual": True,
                "mandatory": True,
                "link": None,
                "valid_until": None,
                "data": {},
                "schema": {},
            },
        )
        assert resp.status_code == 201
        premise1_data = resp.json()
        premise1_id = UUID(premise1_data["id"])

        # 3. Создаём вторую вводную
        resp = await app.post(
            f"/api/projects/{project_id}/premises",
            json={
                "category": "contract",
                "name": "Вторая вводная",
                "source": "test",
                "date": None,
                "actual": True,
                "mandatory": True,
                "link": None,
                "valid_until": None,
                "data": {},
                "schema": {},
            },
        )
        assert resp.status_code == 201
        premise2_data = resp.json()
        premise2_id = UUID(premise2_data["id"])

        # 4. Создаём цель без связей
        goal_id = uuid4()
        resp = await app.post(
            f"/api/projects/{project_id}/goals",
            json={
                "formulation": "Тестовая цель",
                "premise_ids": [],
                "deadline": None,
                "responsible_id": None,
                "priority": 1,
                "state": "plan",
                "verification_status": "requires_check",
                "created_by": None,
            },
        )
        assert resp.status_code == 201
        goal_data = resp.json()
        goal_id = UUID(goal_data["id"])
        assert goal_data["premise_ids"] == []

        # 5. PATCH: добавляем первую вводную
        resp = await app.patch(
            f"/api/goals/{goal_id}",
            json={"premise_ids": [str(premise1_id)]},
        )
        assert resp.status_code == 200
        goal_data = resp.json()
        assert sorted(goal_data["premise_ids"]) == [str(premise1_id)]

        # 6. GET /goals/{id} — проверяем premise_ids
        resp = await app.get(f"/api/goals/{goal_id}")
        assert resp.status_code == 200
        goal_data = resp.json()
        assert sorted(goal_data["premise_ids"]) == [str(premise1_id)]

        # 7. GET /projects/{id}/goals — проверяем premise_ids у цели
        resp = await app.get(f"/api/projects/{project_id}/goals")
        assert resp.status_code == 200
        goals_data = resp.json()
        goal_from_list = next(g for g in goals_data if UUID(g["id"]) == goal_id)
        assert sorted(goal_from_list["premise_ids"]) == [str(premise1_id)]

        # 8. PATCH: очищаем premise_ids
        resp = await app.patch(
            f"/api/goals/{goal_id}",
            json={"premise_ids": []},
        )
        assert resp.status_code == 200
        goal_data = resp.json()
        assert goal_data["premise_ids"] == []

        # 9. GET — убеждаемся, что пусто
        resp = await app.get(f"/api/goals/{goal_id}")
        assert resp.status_code == 200
        goal_data = resp.json()
        assert goal_data["premise_ids"] == []

        # 10. PATCH: заменяем на вторую вводную
        resp = await app.patch(
            f"/api/goals/{goal_id}",
            json={"premise_ids": [str(premise2_id)]},
        )
        assert resp.status_code == 200
        goal_data = resp.json()
        assert sorted(goal_data["premise_ids"]) == [str(premise2_id)]

        # 11. GET — убеждаемся, что заменилась
        resp = await app.get(f"/api/goals/{goal_id}")
        assert resp.status_code == 200
        goal_data = resp.json()
        assert sorted(goal_data["premise_ids"]) == [str(premise2_id)]
