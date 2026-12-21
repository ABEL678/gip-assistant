"""Тесты роутов Decision (9 бизнес-кейсов + 3 изоляционных).

httpx.AsyncClient + ASGITransport (не TestClient — несовместим с
FastAPI 0.143.x + middleware). Отдельный FastAPI app на тест,
мок сервиса через app.dependency_overrides.

Долг №1, батч 6 (ветка `fix/gip-isolation-batch6`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард: `project_repo`, `project_member_repo` (общие фейки) и `decision_repo`
(ветка `decision_id`). Отказ изоляции проверяется парными кейсами
(«участник → 200/201/204» и «чужой → 404 с телом `NOT_FOUND_DETAIL`») плюс
мета-тестом «гвард не заглушён».

Доказательство, что кейсы измеряют именно защиту: фейки гварда отдают
**существующее** решение (сервис готов вернуть его же), поэтому единственный
источник 404 в негативном кейсе — решение политики доступа, а не «строки
нет» (мутации M1/M2 в записке `_analysis/gip_debt1_batch6.md`).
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
from backend.src.adapters.api.routes.decisions import router as decisions_router
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import DecisionState
from backend.tests.auth_test_utils import (
    PERMISSIVE_MEMBERSHIP,
    TEST_USER,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)


def _make_decision(
    id: UUID = None,
    project_id: UUID = None,
    formulation: str = "Определить способ реализации",
    state: DecisionState = DecisionState.PLAN,
):
    """Мок доменной сущности Decision (dataclass-like)."""
    decision = AsyncMock()
    decision.id = id or uuid4()
    decision.project_id = project_id or uuid4()
    decision.formulation = formulation
    decision.rationale = "Срок из вводных"
    decision.context = None
    decision.deadline = date(2026, 12, 1)
    decision.state = state
    decision.created_by = None
    decision.premise_ids = [uuid4(), uuid4()]
    decision.goal_ids = [uuid4()]
    decision.created_at = datetime.now(UTC)
    decision.updated_at = datetime.now(UTC)
    # След «утверждено из предложения» (G-B06): у обычного решения пуст.
    decision.source_proposal_id = None
    decision.proposal_approved_by = None
    decision.proposal_approved_at = None
    return decision


def _make_proposal(formulation: str = "Определить способ реализации цели: X"):
    """Мок доменной сущности DecisionProposal (эфемерная)."""
    proposal = AsyncMock()
    proposal.id = uuid4()
    proposal.formulation = formulation
    proposal.rationale = None
    proposal.state = DecisionState.PLAN
    proposal.premise_ids = []
    proposal.goal_ids = [uuid4()]
    proposal.rule = "goal_без_решения"
    # Статус ревью предложения (G-B06).
    proposal.status = "active"
    proposal.rejected_by = None
    proposal.rejected_at = None
    proposal.rejection_reason = None
    return proposal


class _GuardRepos:
    """Репозитории, которые читает живой гвард: решение существует.

    Фейк намеренно не зависит от запрошенного id: гвард идёт по цепочке
    `decision_id` → `project_id`, и 404 в негативном кейсе обязан приходить от
    политики доступа (`domain/services/project_access.py`), а не от
    отсутствующей строки.
    """

    def __init__(self) -> None:
        self.project_id = uuid4()
        self.decision = Decision(
            project_id=self.project_id,
            formulation="Решение доступного проекта",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    def decision_repo(self) -> AsyncMock:
        return AsyncMock(get_by_id=AsyncMock(return_value=self.decision))


def _app(
    service: AsyncMock,
    proposal_service: AsyncMock,
    *,
    actor: User | None = None,
    member_scope=PERMISSIVE_MEMBERSHIP,
    guard: _GuardRepos | None = None,
) -> FastAPI:
    """Приложение решений с **живым** гвардом изоляции."""
    from backend.src.adapters.api.dependencies import (
        get_decision_proposal_service,
        get_decision_service,
    )

    guard = guard or _GuardRepos()
    app = FastAPI()
    app.include_router(decisions_router)

    app.dependency_overrides[get_current_user] = lambda: actor or TEST_USER
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_decision_repo] = guard.decision_repo

    app.dependency_overrides[get_decision_service] = lambda: service
    app.dependency_overrides[get_decision_proposal_service] = lambda: proposal_service
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestDecisionsRoutes:
    """Тесты роутов Decision."""

    @pytest.fixture
    async def mock_service(self):
        """Мокированный DecisionService."""
        service = AsyncMock()
        service.get = AsyncMock()
        service.list_by_project = AsyncMock()
        service.create = AsyncMock()
        service.update = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def mock_proposal_service(self):
        """Мокированный DecisionProposalService."""
        service = AsyncMock()
        service.propose_decisions = AsyncMock()
        return service

    @pytest.fixture
    async def client(self, mock_service, mock_proposal_service):
        """AsyncClient с моками зависимостей и живым гвардом."""
        app = _app(mock_service, mock_proposal_service)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        app.dependency_overrides.clear()

    async def test_list_decisions(self, client, mock_service):
        """GET /api/projects/{id}/decisions — 200, список."""
        project_id = uuid4()
        mock_service.list_by_project.return_value = [_make_decision()]

        response = await client.get(f"/api/projects/{project_id}/decisions")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["formulation"] == "Определить способ реализации"

    async def test_create_decision(self, client, mock_service):
        """POST /api/projects/{id}/decisions — 201."""
        project_id = uuid4()
        created = _make_decision(project_id=project_id)
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/decisions",
            json={"formulation": "Определить способ реализации"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["formulation"] == "Определить способ реализации"
        assert data["state"] == "plan"
        assert "id" in data

    async def test_create_decision_value_error(self, client, mock_service):
        """POST: сервис кидает ValueError — 400, не 500."""
        project_id = uuid4()
        mock_service.create.side_effect = ValueError("Проект не найден")

        response = await client.post(
            f"/api/projects/{project_id}/decisions",
            json={"formulation": "Test"},
        )

        assert response.status_code == 400
        assert response.json()["detail"] == "Проект не найден"

    async def test_get_decision_by_id(self, client, mock_service):
        """GET /api/decisions/{id} — 200."""
        decision_id = uuid4()
        mock_service.get.return_value = _make_decision(id=decision_id)

        response = await client.get(f"/api/decisions/{decision_id}")

        assert response.status_code == 200
        assert response.json()["id"] == str(decision_id)

    async def test_get_decision_not_found(self, client, mock_service):
        """GET /api/decisions/{id} — 404.

        Гвард видит своё существующее решение, поэтому этот 404 — собственный
        ответ роута, а не отказ изоляции: тело отличается от
        `NOT_FOUND_DETAIL`.
        """
        mock_service.get.return_value = None

        response = await client.get(f"/api/decisions/{uuid4()}")

        assert response.status_code == 404
        assert response.json()["detail"] != NOT_FOUND_DETAIL

    async def test_update_decision(self, client, mock_service):
        """PATCH /api/decisions/{id} — 200."""
        decision_id = uuid4()
        updated = _make_decision(id=decision_id, formulation="Обновлённое решение")
        mock_service.update.return_value = updated

        response = await client.patch(
            f"/api/decisions/{decision_id}",
            json={"formulation": "Обновлённое решение"},
        )

        assert response.status_code == 200
        assert response.json()["formulation"] == "Обновлённое решение"

    async def test_delete_decision(self, client, mock_service):
        """DELETE /api/decisions/{id} — 204."""
        response = await client.delete(f"/api/decisions/{uuid4()}")

        assert response.status_code == 204

    async def test_get_decision_proposals(self, client, mock_proposal_service):
        """GET /api/projects/{id}/decisions/proposals — 200."""
        project_id = uuid4()
        mock_proposal_service.propose_decisions.return_value = [_make_proposal()]

        response = await client.get(
            f"/api/projects/{project_id}/decisions/proposals"
        )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["rule"] == "goal_без_решения"

    async def test_approve_decision_proposal(self, client, mock_service):
        """POST /api/projects/{id}/decisions/from-proposal — 201."""
        project_id = uuid4()
        created = _make_decision(
            project_id=project_id,
            formulation="Определить способ реализации цели: X",
        )
        mock_service.create.return_value = created

        response = await client.post(
            f"/api/projects/{project_id}/decisions/from-proposal",
            json={
                "formulation": "Определить способ реализации цели: X",
                "rationale": "Срок из вводных",
                "premise_ids": [str(uuid4())],
                "goal_ids": [str(uuid4())],
            },
        )

        assert response.status_code == 201
        assert response.json()["formulation"] == "Определить способ реализации цели: X"


# ============================================================
# Изоляция решений по членству (долг №1, батч 6)
# ============================================================


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутера: тогда изоляционные кейсы снова ничего не докажут.
    """
    app = _app(AsyncMock(), AsyncMock())

    assert enforce_ownership not in app.dependency_overrides
    assert require_permission not in app.dependency_overrides
    router_guards = {item.dependency for item in decisions_router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер решений потерял гвард изоляции: изоляционные кейсы модуля "
        "перестанут что-либо доказывать"
    )
    assert require_permission in router_guards, (
        "роутер решений потерял ролевой гейт: отказ по роли больше не отличим "
        "от отказа изоляции"
    )


@pytest.mark.asyncio
async def test_foreign_decisions_404():
    """Чужой проект и чужое решение — 404 с телом гварда на всех ветках.

    Строки существуют (фейки гварда отдают решение, сервис готов вернуть его
    же), актор — не администратор без членства, поэтому при снятой защите
    кейс получает 200/201/204 и падает: он измеряет именно отказ гварда.
    """
    guard = _GuardRepos()
    service = AsyncMock(
        get=AsyncMock(return_value=guard.decision),
        list_by_project=AsyncMock(return_value=[guard.decision]),
        create=AsyncMock(return_value=guard.decision),
        update=AsyncMock(return_value=guard.decision),
        delete=AsyncMock(return_value=None),
    )
    app = _app(
        service,
        AsyncMock(),
        actor=make_actor(),
        member_scope=uuid4(),
        guard=guard,
    )

    async with _client(app) as client:
        listed = await client.get(f"/api/projects/{guard.project_id}/decisions")
        created = await client.post(
            f"/api/projects/{guard.project_id}/decisions",
            json={"formulation": "Чужое решение"},
        )
        read = await client.get(f"/api/decisions/{guard.decision.id}")
        updated = await client.patch(
            f"/api/decisions/{guard.decision.id}",
            json={"formulation": "Правка чужого"},
        )
        deleted = await client.delete(f"/api/decisions/{guard.decision.id}")

    for response in (listed, created, read, updated, deleted):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio
async def test_member_decisions_200():
    """Участник проекта видит и меняет то же решение (парный позитив).

    Та же пара строк и те же запросы, что в `test_foreign_decisions_404`,
    меняется только членство актора — иначе негатив доказывал бы лишь
    «что-то не работает».
    """
    guard = _GuardRepos()
    service = AsyncMock(
        get=AsyncMock(return_value=guard.decision),
        list_by_project=AsyncMock(return_value=[guard.decision]),
        create=AsyncMock(return_value=guard.decision),
        update=AsyncMock(return_value=guard.decision),
        delete=AsyncMock(return_value=None),
    )
    app = _app(
        service,
        AsyncMock(),
        actor=make_actor(),
        member_scope=guard.project_id,
        guard=guard,
    )

    async with _client(app) as client:
        listed = await client.get(f"/api/projects/{guard.project_id}/decisions")
        created = await client.post(
            f"/api/projects/{guard.project_id}/decisions",
            json={"formulation": "Своё решение"},
        )
        read = await client.get(f"/api/decisions/{guard.decision.id}")
        updated = await client.patch(
            f"/api/decisions/{guard.decision.id}",
            json={"formulation": "Правка своего"},
        )
        deleted = await client.delete(f"/api/decisions/{guard.decision.id}")

    assert listed.status_code == 200, listed.text
    assert created.status_code == 201, created.text
    assert read.status_code == 200, read.text
    assert updated.status_code == 200, updated.text
    assert deleted.status_code == 204, deleted.text
