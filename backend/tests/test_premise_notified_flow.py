"""Сквозной тест признака `Premise.notified` (DOMAIN.md §4.4.1).

Проверяет живой поток целиком: HTTP → роут вводных (с живым гвардом) → DTO →
`PremiseService` → правило `verdict_staleness` → репозиторий целей.

Что доказывается:
1. Правка доказательства (`PATCH /premises/{id}` с изменением `data`) ставит
   `notified=false`, а ранее подтверждённая цель уходит в `changed_silently`
   (правило M-2: сигнал не понижается сам).
2. Ознакомление (`POST /premises/{id}/acknowledge`) возвращает `notified=true`
   и переводит цель из `changed_silently` в **`requires_check`** — это и есть
   достижимость `requires_check` в живом потоке, которой не хватало:
   без признака `notified` снять «изменено молча» было нечем, кроме повторной
   перепроверки вердикта.
3. Идемпотентность ознакомления и отсутствие побочных эффектов у чужой вводной.

Ветка `not_confirmed → requires_check` здесь **не** проверяется и не меняется —
вопрос остаётся владельцу (аудит `feat/validator-agent`, m-1).

Репозитории — in-memory реализации портов (без PostgreSQL): таблица
`premises` в dev-базе ещё не содержит колонку `notified` (миграция
`b8d2f0a1c3e7` не накатывалась по условию задачи), поэтому БД-раунд-трип
проверяется отдельно после `alembic upgrade head`.
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_premise_service,
)
from backend.src.adapters.api.routes.premises import router as premises_router
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.ports.repositories import (
    GoalRepository,
    PremiseRepository,
)
from backend.src.domain.services.premise_service import PremiseService
from backend.src.domain.services.verdict_staleness import (
    verdict_after_acknowledgement,
)
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    ProjectMemberRole,
    VerificationStatus,
)
from backend.tests.auth_test_utils import TEST_USER

# ---------- In-memory репозитории (реальные порты, без БД) ----------


class InMemoryPremiseRepository(PremiseRepository):
    """Реализация порта вводных в памяти."""

    def __init__(self, *premises: Premise) -> None:
        self.items: dict[UUID, Premise] = {p.id: p for p in premises}

    async def get_by_id(self, premise_id: UUID) -> Premise | None:
        return self.items.get(premise_id)

    async def list_by_project(self, project_id: UUID) -> list[Premise]:
        return [p for p in self.items.values() if p.project_id == project_id]

    async def list_by_source_goal(self, goal_id: UUID) -> list[Premise]:
        return [p for p in self.items.values() if p.source_goal_id == goal_id]

    async def save(self, premise: Premise) -> Premise:
        now = datetime.now(UTC)
        if premise.created_at is None:
            premise.created_at = now
        premise.updated_at = now
        self.items[premise.id] = premise
        return premise

    async def delete(self, premise_id: UUID) -> None:
        self.items.pop(premise_id, None)


class InMemoryGoalRepository(GoalRepository):
    """Реализация порта целей в памяти."""

    def __init__(self, *goals: Goal) -> None:
        self.items: dict[UUID, Goal] = {g.id: g for g in goals}

    async def get_by_id(self, goal_id: UUID) -> Goal | None:
        return self.items.get(goal_id)

    async def list_by_project(self, project_id: UUID) -> list[Goal]:
        return [g for g in self.items.values() if g.project_id == project_id]

    async def save(self, goal: Goal) -> Goal:
        self.items[goal.id] = goal
        return goal

    async def delete(self, goal_id: UUID) -> None:
        self.items.pop(goal_id, None)


# ---------- Сборка приложения ----------


def _make_premise(
    *,
    project_id: UUID,
    data: dict | None = None,
    notified: bool = True,
) -> Premise:
    now = datetime.now(UTC)
    return Premise(
        id=uuid4(),
        project_id=project_id,
        category=PremiseCategory.CONTRACT,
        name="Договор на разработку",
        source="test",
        date=date(2026, 1, 10),
        data=data or {},
        notified=notified,
        created_at=now,
        updated_at=now,
    )


def _make_goal(
    *,
    project_id: UUID,
    premise: Premise,
    status: VerificationStatus,
) -> Goal:
    return Goal(
        id=uuid4(),
        project_id=project_id,
        formulation="Разработать РД",
        verification_status=status,
        premise_ids=[premise.id],
    )


def _app(
    *,
    premise_repo: PremiseRepository,
    goal_repo: GoalRepository,
    project_id: UUID,
) -> FastAPI:
    """Приложение из роутера вводных: живой гвард, живой сервис, фейк-репозитории."""
    app = FastAPI()
    app.include_router(premises_router)

    async def _member(pid, user_id):
        if pid == project_id:
            return ProjectMember(
                project_id=pid,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    app.dependency_overrides[deps.get_current_user] = lambda: TEST_USER
    app.dependency_overrides[deps.get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(
            return_value=Project(
                id=project_id, name="Проект", code="PRJ-1", stage="PD"
            )
        )
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_member)
    )
    app.dependency_overrides[deps.get_premise_repo] = lambda: premise_repo
    app.dependency_overrides[get_premise_service] = lambda: PremiseService(
        premise_repo, goal_repo
    )
    # get_current_user импортируется роутером из dependencies — переопределяем
    # оба имени, чтобы подмена действовала в любом варианте резолва.
    app.dependency_overrides[get_current_user] = lambda: TEST_USER
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


# ---------- Правило (юнит, но рядом с потоком) ----------


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (VerificationStatus.CHANGED_SILENTLY, VerificationStatus.REQUIRES_CHECK),
        (VerificationStatus.CONFIRMED, None),
        (VerificationStatus.REQUIRES_CHECK, None),
        (VerificationStatus.NOT_CONFIRMED, None),
        (VerificationStatus.NO_DATA, None),
    ],
)
def test_verdict_after_acknowledgement_only_lifts_changed_silently(
    current: VerificationStatus,
    expected: VerificationStatus | None,
):
    """Ознакомление снимает только «изменено молча»; прочие статусы не трогает."""
    assert verdict_after_acknowledgement(current) is expected


# ---------- (а) Изменение доказательства → notified=false ----------


@pytest.mark.asyncio
async def test_evidence_change_marks_premise_unnotified():
    """PATCH с изменением `data` → `notified=false` в ответе и в репозитории."""
    project_id = uuid4()
    premise = _make_premise(
        project_id=project_id,
        data={"deadline": {"value": "2026-10-20", "owner": "ГИП"}},
    )
    repo = InMemoryPremiseRepository(premise)
    app = _app(
        premise_repo=repo,
        goal_repo=InMemoryGoalRepository(),
        project_id=project_id,
    )

    response = await _request(
        app,
        "PATCH",
        f"/api/premises/{premise.id}",
        {"data": {"deadline": {"value": "2026-12-01", "owner": "ГИП"}}},
    )

    assert response.status_code == 200, response.text
    assert response.json()["notified"] is False
    assert (await repo.get_by_id(premise.id)).notified is False


@pytest.mark.asyncio
async def test_confirmed_goal_does_not_stay_confirmed_after_change():
    """Сквозной путь (а): подтверждённая цель → `changed_silently`, не гаснет."""
    project_id = uuid4()
    premise = _make_premise(
        project_id=project_id,
        data={"deadline": {"value": "2026-10-20", "owner": "ГИП"}},
    )
    goal = _make_goal(
        project_id=project_id,
        premise=premise,
        status=VerificationStatus.CONFIRMED,
    )
    goal_repo = InMemoryGoalRepository(goal)
    app = _app(
        premise_repo=InMemoryPremiseRepository(premise),
        goal_repo=goal_repo,
        project_id=project_id,
    )

    response = await _request(
        app,
        "PATCH",
        f"/api/premises/{premise.id}",
        {"data": {"deadline": {"value": "2026-12-01", "owner": "ГИП"}}},
    )

    assert response.status_code == 200, response.text
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.CHANGED_SILENTLY
    )


# ---------- (б) Ознакомление → requires_check достижим ----------


@pytest.mark.asyncio
async def test_acknowledgement_makes_requires_check_reachable():
    """Сквозной путь (б): изменение → `changed_silently` → ознакомление → `requires_check`.

    Это и есть недостающее звено: без `notified` ознакомление нечем выразить,
    и `requires_check` для ранее подтверждённой цели был недостижим.
    """
    project_id = uuid4()
    premise = _make_premise(
        project_id=project_id,
        data={"deadline": {"value": "2026-10-20", "owner": "ГИП"}},
    )
    goal = _make_goal(
        project_id=project_id,
        premise=premise,
        status=VerificationStatus.CONFIRMED,
    )
    premise_repo = InMemoryPremiseRepository(premise)
    goal_repo = InMemoryGoalRepository(goal)
    app = _app(
        premise_repo=premise_repo,
        goal_repo=goal_repo,
        project_id=project_id,
    )

    changed = await _request(
        app,
        "PATCH",
        f"/api/premises/{premise.id}",
        {"data": {"deadline": {"value": "2026-12-01", "owner": "ГИП"}}},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["notified"] is False
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.CHANGED_SILENTLY
    )

    ack = await _request(
        app, "POST", f"/api/premises/{premise.id}/acknowledge"
    )

    assert ack.status_code == 200, ack.text
    assert ack.json()["notified"] is True
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.REQUIRES_CHECK
    )


@pytest.mark.asyncio
async def test_acknowledgement_is_idempotent():
    """Повторное ознакомление не меняет состояние и не трогает вердикт."""
    project_id = uuid4()
    premise = _make_premise(project_id=project_id, notified=False)
    goal = _make_goal(
        project_id=project_id,
        premise=premise,
        status=VerificationStatus.CHANGED_SILENTLY,
    )
    goal_repo = InMemoryGoalRepository(goal)
    app = _app(
        premise_repo=InMemoryPremiseRepository(premise),
        goal_repo=goal_repo,
        project_id=project_id,
    )

    first = await _request(app, "POST", f"/api/premises/{premise.id}/acknowledge")
    second = await _request(app, "POST", f"/api/premises/{premise.id}/acknowledge")

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["notified"] is True
    assert second.json()["notified"] is True
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.REQUIRES_CHECK
    )


@pytest.mark.asyncio
async def test_acknowledgement_does_not_touch_confirmed_goal():
    """Ознакомление не понижает `confirmed`: снимается только «изменено молча»."""
    project_id = uuid4()
    premise = _make_premise(project_id=project_id, notified=False)
    goal = _make_goal(
        project_id=project_id,
        premise=premise,
        status=VerificationStatus.CONFIRMED,
    )
    goal_repo = InMemoryGoalRepository(goal)
    app = _app(
        premise_repo=InMemoryPremiseRepository(premise),
        goal_repo=goal_repo,
        project_id=project_id,
    )

    response = await _request(
        app, "POST", f"/api/premises/{premise.id}/acknowledge"
    )

    assert response.status_code == 200, response.text
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.CONFIRMED
    )


@pytest.mark.asyncio
async def test_acknowledgement_only_affects_goals_of_the_premise():
    """Ознакомление не снимает сигнал у цели, не связанной с вводной."""
    project_id = uuid4()
    premise = _make_premise(project_id=project_id, notified=False)
    other = _make_premise(project_id=project_id, notified=False)
    unrelated_goal = _make_goal(
        project_id=project_id,
        premise=other,
        status=VerificationStatus.CHANGED_SILENTLY,
    )
    goal_repo = InMemoryGoalRepository(unrelated_goal)
    app = _app(
        premise_repo=InMemoryPremiseRepository(premise, other),
        goal_repo=goal_repo,
        project_id=project_id,
    )

    response = await _request(
        app, "POST", f"/api/premises/{premise.id}/acknowledge"
    )

    assert response.status_code == 200, response.text
    assert (await goal_repo.get_by_id(unrelated_goal.id)).verification_status is (
        VerificationStatus.CHANGED_SILENTLY
    )


@pytest.mark.asyncio
async def test_acknowledgement_unknown_premise_is_404():
    """Ознакомление несуществующей вводной — 404 от гварда владения.

    До сервиса запрос не доходит: `enforce_ownership` (ветка `premise_id`)
    отдаёт 404 раньше. Проверяем именно это — иначе тест утверждал бы код,
    которого в потоке не бывает.
    """
    project_id = uuid4()
    premise = _make_premise(project_id=project_id)
    app = _app(
        premise_repo=InMemoryPremiseRepository(premise),
        goal_repo=InMemoryGoalRepository(),
        project_id=project_id,
    )

    response = await _request(
        app, "POST", f"/api/premises/{uuid4()}/acknowledge"
    )

    assert response.status_code == 404
