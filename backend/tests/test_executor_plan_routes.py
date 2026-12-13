"""Роут-тесты планирования исполнителей (решение владельца).

Приложение поднимается с **живым** гвардом изоляции (`enforce_ownership`):
подменяются только актор, сессия, репозитории гварда и сервис. Сервис — не
заглушка: он собран из домена (`SectionExecutorPlanService`) поверх фейковых
репозиториев, поэтому кейсы проверяют всю цепочку «HTTP → сервис → домен →
код ответа», включая отказы.

Покрытые отказы: `401` без токена, `403` — актор не ГИП и не руководитель
раздела, `404` — этап/раздел/история не найдены, `409` — сумма своих сил и
субподряда больше объёма либо объём неизвестен, `422` — отрицательные часы.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_section_executor_plan_service,
)
from backend.src.adapters.api.routes.executor_plans import router as plans_router
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.user import User
from backend.src.domain.services.section_executor_plan_service import (
    SectionExecutorPlanService,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    ReleaseStageStatus,
    SpineContract,
    StageType,
    UserRole,
)
from backend.tests.auth_test_utils import (
    PERMISSIVE_MEMBERSHIP,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)

MONDAY = date(2027, 3, 1)
FRIDAY = date(2027, 3, 5)
PROJECT_ID = uuid4()


# ---------------------------------------------------------------------------
# Фейковые репозитории (в памяти) — те же, что в сервисных тестах, но короче:
# здесь проверяется код ответа, а не содержимое истории.
# ---------------------------------------------------------------------------


class _StageRepo:
    def __init__(self, stage: ReleaseStage) -> None:
        self.stage = stage

    async def get(self, stage_id: UUID) -> ReleaseStage | None:
        return self.stage if self.stage.id == stage_id else None


class _ProgressRepo:
    def __init__(self, rows: list[StageProgress]) -> None:
        self.rows = rows

    async def list_by_stage(
        self, release_stage_id: UUID, *, contract: SpineContract | None = None
    ) -> list[StageProgress]:
        return [
            row
            for row in self.rows
            if row.release_stage_id == release_stage_id
            and (contract is None or row.contract is contract)
        ]


class _SectionRepo:
    def __init__(self, sections: list[ProjectSection]) -> None:
        self.sections = sections

    async def get_by_id(self, section_id: UUID) -> ProjectSection | None:
        return next((s for s in self.sections if s.id == section_id), None)

    async def list_by_project(self, project_id: UUID) -> list[ProjectSection]:
        return [s for s in self.sections if s.project_id == project_id]


class _MemberRepo:
    def __init__(self, membership: ProjectMember | None) -> None:
        self.membership = membership

    async def get_by_project_and_user(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMember | None:
        candidate = self.membership
        if (
            candidate is None
            or candidate.project_id != project_id
            or candidate.user_id != user_id
        ):
            return None
        return candidate


class _MemberSectionRepo:
    def __init__(self, sections: list[ProjectSection]) -> None:
        self.sections = sections

    async def list_sections(self, member_id: UUID) -> list[ProjectSection]:
        return self.sections


class _PlanRepo:
    def __init__(self) -> None:
        self.plans: dict[tuple[UUID, UUID], dict] = {}
        self.history: list[dict] = []

    async def get(self, release_stage_id: UUID, project_section_id: UUID):
        stored = self.plans.get((release_stage_id, project_section_id))
        if stored is None:
            return None
        return _Plan(**stored)

    async def list_by_stage(self, release_stage_id: UUID):
        return [
            _Plan(**stored)
            for (stage_id, _), stored in self.plans.items()
            if stage_id == release_stage_id
        ]

    async def save(self, plan):
        stored = _Plan(
            id=plan.id or uuid4(),
            project_id=plan.project_id,
            release_stage_id=plan.release_stage_id,
            project_section_id=plan.project_section_id,
            section_code=plan.section_code,
            norm_hours_volume=plan.norm_hours_volume,
            required_executors=plan.required_executors,
            own_hours=plan.own_hours,
            subcontract_hours=plan.subcontract_hours,
            decided_by=plan.decided_by,
            decided_at=datetime.now(UTC),
        )
        self.plans[(plan.release_stage_id, plan.project_section_id)] = (
            stored.__dict__
        )
        return stored

    async def add_history(self, entry) -> None:
        self.history.append(
            {
                "id": uuid4(),
                "plan_id": entry.plan_id,
                "action": entry.action,
                "old_own_hours": entry.old_own_hours,
                "old_subcontract_hours": entry.old_subcontract_hours,
                "new_own_hours": entry.new_own_hours,
                "new_subcontract_hours": entry.new_subcontract_hours,
                "norm_hours_volume": entry.norm_hours_volume,
                "changed_by": entry.changed_by,
                "changed_at": datetime.now(UTC),
            }
        )

    async def list_history(self, plan_id: UUID):
        return [
            _History(**entry)
            for entry in self.history
            if entry["plan_id"] == plan_id
        ]


class _Plan:
    """Плоский снимок решения (сервису нужны атрибуты, а не класс)."""

    def __init__(self, **fields) -> None:
        self.__dict__.update(fields)

    @property
    def unassigned_hours(self) -> Decimal:
        rest = self.norm_hours_volume - self.own_hours - self.subcontract_hours
        return max(Decimal("0"), rest)


class _History:
    def __init__(self, **fields) -> None:
        self.__dict__.update(fields)


# ---------------------------------------------------------------------------
# Сборка приложения
# ---------------------------------------------------------------------------


#: Этап и раздел — **один** объект на модуль: гвард изоляции резолвит этап по
#: `release_stage_id` из query, а сервис читает его из своего репозитория по
#: тому же id. Разные экземпляры давали бы «чужой этап» на собственном кейсе.
STAGE = ReleaseStage(
    project_id=PROJECT_ID,
    name="Этап ПД по договору",
    stage=StageType.PD,
    status=ReleaseStageStatus.IN_PROGRESS,
    planned_start_date=MONDAY,
    planned_end_date=FRIDAY,
    section_codes=["АР"],
)

SECTION = ProjectSection(
    project_id=PROJECT_ID,
    code="АР",
    name="Архитектурные решения",
    order=1,
)


def _stage_repo_stub() -> object:
    """Репозиторий этапа для гварда: запрошенный этап существует в проекте."""
    return _StageRepo(STAGE)


def _k4(stage_id: UUID, burnup: list[dict] | None = None) -> StageProgress:
    return StageProgress(
        release_stage_id=stage_id,
        contract=SpineContract.K4,
        external_id="K4-1",
        payload_version="2.7",
        burnup=(
            burnup
            if burnup is not None
            else [
                {
                    "section_code": "АР",
                    "total_norm_hours": 800,
                    "accepted_norm_hours": 0,
                }
            ]
        ),
        received_at=datetime(2027, 1, 10, tzinfo=UTC),
    )


def _service(
    *,
    actor: User,
    burnup: list[dict] | None = None,
    lead: bool = False,
) -> tuple[SectionExecutorPlanService, _PlanRepo]:
    """Сервис на фейках: К4 (объём), К2 (срок), права и решения в памяти."""
    stage = STAGE
    section = SECTION
    plans = _PlanRepo()
    membership = (
        ProjectMember(
            project_id=PROJECT_ID,
            user_id=actor.id,
            role_in_project=ProjectMemberRole.GROUP_LEAD,
        )
        if lead
        else ProjectMember(
            project_id=PROJECT_ID,
            user_id=actor.id,
            role_in_project=ProjectMemberRole.OBSERVER,
        )
    )
    service = SectionExecutorPlanService(
        stage_repo=_StageRepo(stage),
        progress_repo=_ProgressRepo([_k4(stage.id, burnup)]),
        section_repo=_SectionRepo([section]),
        member_repo=_MemberRepo(membership),
        member_section_repo=_MemberSectionRepo([section]),
        plan_repo=plans,
    )
    return service, plans


def _app(
    user: User | None,
    service: SectionExecutorPlanService | None,
    *,
    member_scope=PERMISSIVE_MEMBERSHIP,
) -> FastAPI:
    app = FastAPI()
    app.include_router(plans_router)
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_release_stage_repo] = _stage_repo_stub
    if service is not None:
        app.dependency_overrides[get_section_executor_plan_service] = lambda: (
            service
        )
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


def _plan_url() -> str:
    return f"/api/projects/{PROJECT_ID}/executor-plans"


# ---------------------------------------------------------------------------
# Кейсы
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_endpoints_require_jwt() -> None:
    """Без токена планирование закрыто на всех трёх маршрутах."""
    stage_id = uuid4()
    service, _ = _service(actor=make_actor(UserRole.GIP))
    app = _app(None, service)
    async with _client(app) as client:
        responses = [
            await client.get(
                _plan_url(), params={"release_stage_id": str(stage_id)}
            ),
            await client.get(
                f"{_plan_url()}/history",
                params={
                    "release_stage_id": str(stage_id),
                    "project_section_id": str(uuid4()),
                },
            ),
            await client.put(
                _plan_url(),
                json={
                    "release_stage_id": str(stage_id),
                    "project_section_id": str(uuid4()),
                    "own_hours": "10",
                    "subcontract_hours": "5",
                },
            ),
        ]
    assert [r.status_code for r in responses] == [401, 401, 401]


@pytest.mark.asyncio(loop_scope="function")
async def test_gip_sees_cards_with_demand() -> None:
    """ГИП получает карточку: объём, срок, люди и объяснение расчёта."""
    actor = make_actor(UserRole.GIP)
    service, _ = _service(actor=actor)
    stage_id = STAGE.id
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.get(
            _plan_url(), params={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    card = body[0]
    assert card["section_code"] == "АР"
    assert card["demand"]["state"] == "available"
    assert card["demand"]["required_executors"] == 20
    assert card["demand"]["working_days"] == 5
    assert card["demand"]["planned_end_date"] == FRIDAY.isoformat()
    assert "20" in card["explanation"]
    assert card["decision"] is None


@pytest.mark.asyncio(loop_scope="function")
async def test_not_available_state_is_explicit() -> None:
    """Нет объёма в К4 — `not_available/no_volume`, а не ноль исполнителей."""
    actor = make_actor(UserRole.GIP)
    service, _ = _service(actor=actor, burnup=[])
    stage_id = STAGE.id
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.get(
            _plan_url(), params={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == 200, response.text
    demand = response.json()[0]["demand"]
    assert demand["state"] == "not_available"
    assert demand["reason"] == "no_volume"
    assert demand["required_executors"] is None
    assert demand["reason_text"]


@pytest.mark.asyncio(loop_scope="function")
async def test_section_lead_puts_decision_and_sees_history() -> None:
    """Руководитель раздела пишет решение по своему разделу и видит историю."""
    actor = make_actor(UserRole.GROUP_LEAD)
    service, _ = _service(actor=actor, lead=True)
    stage_id = STAGE.id
    section_id = SECTION.id
    app = _app(actor, service)
    async with _client(app) as client:
        saved = await client.put(
            _plan_url(),
            json={
                "release_stage_id": str(stage_id),
                "project_section_id": str(section_id),
                "own_hours": "100",
                "subcontract_hours": "40",
            },
        )
        history = await client.get(
            f"{_plan_url()}/history",
            params={
                "release_stage_id": str(stage_id),
                "project_section_id": str(section_id),
            },
        )
    assert saved.status_code == 200, saved.text
    decision = saved.json()["decision"]
    # Decimal сериализуется без хвостовых нулей: сравниваем значения, не строки.
    assert Decimal(decision["own_hours"]) == Decimal("100")
    assert Decimal(decision["subcontract_hours"]) == Decimal("40")
    assert Decimal(decision["unassigned_hours"]) == Decimal("660")
    assert decision["decided_by"] == str(actor.id)

    assert history.status_code == 200, history.text
    entries = history.json()
    assert len(entries) == 1
    assert entries[0]["action"] == "created"
    assert Decimal(entries[0]["new_own_hours"]) == Decimal("100")
    assert entries[0]["changed_by"] == str(actor.id)
    assert entries[0]["changed_at"]


@pytest.mark.asyncio(loop_scope="function")
async def test_decision_above_volume_is_conflict() -> None:
    """Свои силы + субподряд больше объёма — 409, а не «сохранили как есть»."""
    actor = make_actor(UserRole.GIP)
    service, plans = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(),
            json={
                "release_stage_id": str(STAGE.id),
                "project_section_id": str(SECTION.id),
                "own_hours": "700",
                "subcontract_hours": "200",
            },
        )
    assert response.status_code == 409, response.text
    assert "объёма" in response.json()["detail"]
    assert plans.plans == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_negative_hours_are_rejected_by_schema() -> None:
    """Отрицательные часы — ошибка тела запроса (422), до домена не доходит."""
    actor = make_actor(UserRole.GIP)
    service, _ = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(),
            json={
                "release_stage_id": str(STAGE.id),
                "project_section_id": str(SECTION.id),
                "own_hours": "-1",
                "subcontract_hours": "5",
            },
        )
    assert response.status_code == 422


@pytest.mark.asyncio(loop_scope="function")
async def test_observer_cannot_read_plans() -> None:
    """Наблюдатель проекта не планирует: 403 от домена, а не пустой список."""
    actor = make_actor(UserRole.OBSERVER)
    service, _ = _service(actor=actor, lead=False)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.get(
            _plan_url(), params={"release_stage_id": str(STAGE.id)}
        )
    assert response.status_code == 403, response.text


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_and_history_are_not_found() -> None:
    """Чужой/несуществующий этап и история без решения — 404 с общим телом."""
    actor = make_actor(UserRole.GIP)
    service, _ = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        unknown_stage = await client.get(
            _plan_url(), params={"release_stage_id": str(uuid4())}
        )
        no_history = await client.get(
            f"{_plan_url()}/history",
            params={
                "release_stage_id": str(STAGE.id),
                "project_section_id": str(SECTION.id),
            },
        )
    for response in (unknown_stage, no_history):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


# ---------------------------------------------------------------------------
# Правка по аудиту (B-1): норма рабочего дня — границы, роль и внятный отказ
# ---------------------------------------------------------------------------


def _put_body(**extra) -> dict:
    body = {
        "release_stage_id": str(STAGE.id),
        "project_section_id": str(SECTION.id),
        "own_hours": "10",
        "subcontract_hours": "5",
    }
    body.update(extra)
    return body


@pytest.mark.asyncio(loop_scope="function")
async def test_hours_per_day_without_upper_bound_is_refused() -> None:
    """Проба аудита (0.0001 ч) — 422, а не 2 000 000 человек и не 500."""
    actor = make_actor(UserRole.GIP)
    service, plans = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(), json=_put_body(hours_per_day="0.0001")
        )
    assert response.status_code == 422, response.text
    assert plans.plans == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_hours_per_day_above_24_is_refused() -> None:
    """Норма 1000 ч в сутки — тоже отказ валидации (422)."""
    actor = make_actor(UserRole.GIP)
    service, _ = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(), json=_put_body(hours_per_day="1000")
        )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio(loop_scope="function")
async def test_hours_per_day_by_section_lead_is_forbidden() -> None:
    """Руководитель раздела не задаёт норму рабочего дня — 403 от домена.

    Схема значение пропускает (оно в диапазоне), отказ даёт ролевая проверка
    домена: числа спускает ГИП, а руководитель распределяет объём.
    """
    actor = make_actor(UserRole.GROUP_LEAD)
    service, plans = _service(actor=actor, lead=True)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(), json=_put_body(hours_per_day="4")
        )
    assert response.status_code == 403, response.text
    assert "ГИП" in response.json()["detail"]
    assert plans.plans == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_gip_hours_per_day_within_range_is_applied() -> None:
    """Норма ГИПа в диапазоне принимается и попадает в снимок и объяснение."""
    actor = make_actor(UserRole.GIP)
    service, plans = _service(actor=actor)
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(
            _plan_url(), json=_put_body(hours_per_day="4")
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["demand"]["hours_per_day"] == "4"
    assert body["demand"]["required_executors"] == 40  # 800 / (5 × 4)
    assert len(plans.plans) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_huge_volume_does_not_overflow_smallint() -> None:
    """Объём К4, дающий больше 999 человек, — 422 с числами, а не 500 на flush."""
    actor = make_actor(UserRole.GIP)
    service, plans = _service(
        actor=actor,
        burnup=[
            {"section_code": "АР", "total_norm_hours": 10_000_000,
             "accepted_norm_hours": 0}
        ],
    )
    app = _app(actor, service)
    async with _client(app) as client:
        response = await client.put(_plan_url(), json=_put_body())
    assert response.status_code == 422, response.text
    assert "999" in response.json()["detail"]
    assert plans.plans == {}
