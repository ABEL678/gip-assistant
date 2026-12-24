"""Роут-тесты чтения этапа и RFI-привязки (шаг 5.3, тесты 36–39).

Долг №1, батч 5 (ветка `fix/gip-isolation-batch5`): приложение поднимается с
**живым** гвардом `enforce_ownership`. Подменяются только актор, сессия и
репозитории, которые читает гвард. Переведены все ветки гварда, встречающиеся
в маршрутах модуля: `stage_id` (`GET /api/release-stages/{id}/overview`),
query-параметр `release_stage_id` (`GET /api/management-decisions`),
`decision_id` (`GET /api/management-decisions/{id}`) и `item_id`
(`POST /api/backlog-items/{id}/rfi-links`).

Отказ изоляции проверяется парными кейсами («участник → 200» и «чужой → 404 с
телом `NOT_FOUND_DETAIL`») плюс мета-тестом «гвард не заглушён». Доказательство,
что кейсы измеряют защиту: фейки гварда отдают **существующие** строки (этап,
элемент и решение на месте), поэтому единственный источник 404 в негативном
кейсе — решение политики доступа (мутации M1/M2 в записке
`_analysis/gip_debt1_batch5.md`).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL, enforce_ownership
from backend.src.adapters.api.dependencies import (
    get_backlog_item_rfi_link_service,
    get_current_user,
    get_management_decision_repo,
    get_release_stage_view_service,
    get_spine_call_log_repo,
    get_spine_outbox_service,
    get_task_repo,
)
from backend.src.adapters.api.routes.release_stages import router as stages_router
from backend.src.adapters.api.routes.spine import router as spine_router
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    IncrementStatus,
    PresentationOutcomeStatus,
    ReleaseStageStatus,
    StageType,
    UserRole,
)
from backend.src.domain.value_objects.release_stage_overview import (
    BacklogItemOverview,
    ReleaseStageOverview,
)
from backend.tests.auth_test_utils import (
    DEFAULT_ORG,
    PERMISSIVE_MEMBERSHIP,
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)


def _user(role: UserRole) -> User:
    return User(id=uuid4(), name="Test", role=role, organization_id=DEFAULT_ORG)


def _stage(project_id=None) -> ReleaseStage:
    now = datetime.now(UTC)
    return ReleaseStage(
        project_id=project_id or uuid4(),
        name="Этап ПД по договору",
        stage=StageType.PD,
        status=ReleaseStageStatus.IN_PROGRESS,
        planned_start_date=date(2026, 1, 15),
        planned_end_date=date(2026, 6, 30),
        section_codes=["АР"],
        created_at=now,
        updated_at=now,
    )


def _backlog_item(project_id=None, stage_id=None) -> BacklogItem:
    """Элемент бэклога: гвард берёт проект элемента из `item.project_id`."""
    return BacklogItem(
        project_id=project_id or uuid4(),
        release_stage_id=stage_id or uuid4(),
        formulation="Разработка раздела АР",
        estimate_norm_hours=Decimal("120.50"),
        priority=2,
        section_code="АР",
    )


def _overview() -> ReleaseStageOverview:
    stage = _stage()
    item = _backlog_item(project_id=stage.project_id, stage_id=stage.id)
    return ReleaseStageOverview(
        stage=stage,
        items=[
            BacklogItemOverview(
                item=item,
                external_id="BI-1",
                increment_external_id="INC-1",
                increment_status=IncrementStatus.ACCEPTED,
                outcome=PresentationOutcomeStatus.ACCEPTED_WITH_REMARKS,
                outcome_external_id="PR-1",
                remarks_count=2,
            )
        ],
        diagnostics=["комплект INC-2: снимок К3 не принят"],
    )


class _ViewServiceStub:
    def __init__(self, overview: ReleaseStageOverview | None = None) -> None:
        self.overview = overview
        self.calls: list = []

    async def build_overview(self, stage_id):
        self.calls.append(stage_id)
        if self.overview is None:
            raise ValueError(f"релиз-этап не найден: {stage_id}")
        return self.overview


class _DecisionRepoStub:
    def __init__(self, project_id=None) -> None:
        self.calls: list = []
        self.decision = SimpleNamespace(
            id=uuid4(),
            project_id=project_id or uuid4(),
            release_stage_id=uuid4(),
            formulation="Решение этапа",
            rationale=None,
            basis="rule",
            basis_ref=None,
            status="proposed",
            approved_by=None,
            approved_at=None,
            sent_at=None,
            implemented_at=None,
            verified_at=None,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    async def list_by_stage(self, release_stage_id):
        self.calls.append(release_stage_id)
        return [self.decision]

    async def get(self, decision_id):
        return self.decision


class _OutboxStub:
    async def status_counts(self):
        return {"pending": 1, "sent": 2}

    async def reset_dead(self, call_key):
        return False

    async def process_due(self, limit=10):
        return SimpleNamespace(processed=0, sent=0, failed=0, dead=0, errors=[])


class _LogStub:
    async def list_recent(self, limit=50, *, contract=None, external_id=None):
        return []


class _RfiServiceStub:
    def __init__(self, exc: Exception | None = None) -> None:
        self.exc = exc

    async def create(self, item_id, rfi_task_id, **kwargs):
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(
            id=uuid4(),
            backlog_item_id=item_id,
            rfi_task_id=rfi_task_id,
            sla_type="response",
            affects_forecast=True,
            impact_days=None,
        )


class _TaskRepoStub:
    async def get_by_id(self, task_id):
        return None


def _stage_repo_stub(stage: ReleaseStage | None = None) -> object:
    """Репозиторий этапа для гварда: этап с запрошенным id существует.

    `get` — ровно тот метод, который читает гвард (`access.stage_for_access`),
    поэтому фейк не расходится с вызываемым кодом. Проект этапа — предмет
    изоляционной проверки, а не заглушка: у негативного кейса он чужой.
    """
    resolved = stage or _stage()

    async def _get(stage_id):
        return resolved

    return SimpleNamespace(get=_get)


def _backlog_repo_stub(item: BacklogItem | None = None) -> object:
    """Репозиторий бэклога для гварда: ветка `item_id` (`get(item_id)`)."""
    resolved = item or _backlog_item()

    async def _get(item_id):
        return resolved

    return SimpleNamespace(get=_get)


def _app(
    user: User | None,
    overrides: dict,
    *,
    member_scope=PERMISSIVE_MEMBERSHIP,
    stage: ReleaseStage | None = None,
    item: BacklogItem | None = None,
) -> FastAPI:
    """Приложение с **живым** гвардом изоляции."""
    app = FastAPI()
    app.include_router(stages_router)
    app.include_router(spine_router)

    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user

    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_release_stage_repo] = lambda: (
        _stage_repo_stub(stage)
    )
    app.dependency_overrides[deps.get_backlog_item_repo] = lambda: (
        _backlog_repo_stub(item)
    )

    for key, value in overrides.items():
        app.dependency_overrides[key] = value
    return app


def _base_overrides(view=None, decision_repo=None) -> dict:
    return {
        get_release_stage_view_service: lambda: view or _ViewServiceStub(),
        get_management_decision_repo: lambda: decision_repo
        or _DecisionRepoStub(),
        get_spine_outbox_service: lambda: _OutboxStub(),
        get_spine_call_log_repo: lambda: _LogStub(),
        get_backlog_item_rfi_link_service: lambda: _RfiServiceStub(),
        get_task_repo: lambda: _TaskRepoStub(),
    }


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_read_endpoints_require_jwt():
    stage_id = uuid4()
    app = _app(None, _base_overrides())
    async with _client(app) as client:
        responses = [
            await client.get(f"/api/release-stages/{stage_id}/overview"),
            await client.get(
                "/api/management-decisions",
                params={"release_stage_id": str(stage_id)},
            ),
            await client.get("/api/management-decisions/" + str(uuid4())),
            await client.get("/api/spine/health"),
        ]
    assert [r.status_code for r in responses] == [401, 401, 401, 401]


@pytest.mark.asyncio(loop_scope="function")
async def test_overview_200_and_shape():
    view = _ViewServiceStub(_overview())
    app = _app(_user(UserRole.OBSERVER), _base_overrides(view=view))
    async with _client(app) as client:
        response = await client.get(
            f"/api/release-stages/{uuid4()}/overview"
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stage"]["name"] == "Этап ПД по договору"
    assert body["backlog_items"][0]["external_id"] == "BI-1"
    assert body["backlog_items"][0]["increment_status"] == "accepted"
    assert body["backlog_items"][0]["remarks_count"] == 2
    assert body["backlog_items"][0]["presentation_outcome"] == (
        "accepted_with_remarks"
    )
    assert body["diagnostics"] == ["комплект INC-2: снимок К3 не принят"]
    assert body["forecast_source"] == "sod"
    assert view.calls


@pytest.mark.asyncio(loop_scope="function")
async def test_rfi_link_post_requires_gip():
    app = _app(
        _user(UserRole.OBSERVER),
        _base_overrides(),
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/backlog-items/{uuid4()}/rfi-links",
            json={"rfi_task_id": str(uuid4())},
        )
    assert response.status_code == 403


@pytest.mark.asyncio(loop_scope="function")
async def test_rfi_link_post_gip_ok_and_validation():
    app = _app(_user(UserRole.GIP), _base_overrides())
    async with _client(app) as client:
        response = await client.post(
            f"/api/backlog-items/{uuid4()}/rfi-links",
            json={"rfi_task_id": str(uuid4()), "sla_type": "delivery"},
        )
    assert response.status_code == 200
    assert response.json()["sla_type"] == "response"

    rejected = _app(
        _user(UserRole.GIP),
        {
            **_base_overrides(),
            get_backlog_item_rfi_link_service: lambda: _RfiServiceStub(
                ValueError("привязать можно только RFI-задачу")
            ),
        },
    )
    async with _client(rejected) as client:
        response = await client.post(
            f"/api/backlog-items/{uuid4()}/rfi-links",
            json={"rfi_task_id": str(uuid4())},
        )
    assert response.status_code == 400


@pytest.mark.asyncio(loop_scope="function")
async def test_decisions_list_filtered_by_stage():
    repo = _DecisionRepoStub()
    app = _app(_user(UserRole.GIP), _base_overrides(decision_repo=repo))
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.get(
            "/api/management-decisions",
            params={"release_stage_id": str(stage_id)},
        )
        missing = await client.get("/api/management-decisions")
    assert response.status_code == 200
    assert repo.calls == [stage_id]
    assert missing.status_code == 422  # обязателен release_stage_id


# ============================================================
# Изоляция этапа, решения и элемента бэклога (долг №1, батч 5)
# ============================================================


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутеров модуля: тогда изоляционные кейсы снова ничего не докажут.
    """
    app = _app(_user(UserRole.GIP), _base_overrides())

    assert enforce_ownership not in app.dependency_overrides
    for router in (stages_router, spine_router):
        router_guards = {item.dependency for item in router.dependencies}
        assert enforce_ownership in router_guards, (
            f"роутер {router.prefix!r} потерял гвард изоляции: изоляционные "
            "кейсы модуля перестанут что-либо доказывать"
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_foreign_stage_resources_404():
    """Чужой этап, чужое решение и чужой элемент бэклога не видны.

    Гвард идёт четырьмя разными ветками (`stage_id`, query `release_stage_id`,
    `decision_id`, `item_id`); строки существуют, сервисы готовы ответить
    успехом, поэтому при снятой защите кейс получает 200 и падает — он
    измеряет именно отказ гварда.
    """
    project_id = uuid4()
    stage = _stage(project_id=project_id)
    item = _backlog_item(project_id=project_id, stage_id=stage.id)
    decision_repo = _DecisionRepoStub(project_id=project_id)
    view = _ViewServiceStub(_overview())
    app = _app(
        make_actor(),
        _base_overrides(view=view, decision_repo=decision_repo),
        member_scope=uuid4(),
        stage=stage,
        item=item,
    )

    async with _client(app) as client:
        overview = await client.get(f"/api/release-stages/{stage.id}/overview")
        decisions = await client.get(
            "/api/management-decisions",
            params={"release_stage_id": str(stage.id)},
        )
        decision = await client.get(
            f"/api/management-decisions/{decision_repo.decision.id}"
        )
        link = await client.post(
            f"/api/backlog-items/{item.id}/rfi-links",
            json={"rfi_task_id": str(uuid4())},
        )

    for response in (overview, decisions, decision, link):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_member_stage_resources_200():
    """Участник проекта видит те же четыре ресурса — парный позитив.

    Те же строки и те же запросы, что в `test_foreign_stage_resources_404`,
    меняется только членство актора: иначе негатив доказывал бы лишь «что-то
    не работает».
    """
    project_id = uuid4()
    stage = _stage(project_id=project_id)
    item = _backlog_item(project_id=project_id, stage_id=stage.id)
    decision_repo = _DecisionRepoStub(project_id=project_id)
    view = _ViewServiceStub(_overview())
    app = _app(
        make_actor(),
        _base_overrides(view=view, decision_repo=decision_repo),
        member_scope=project_id,
        stage=stage,
        item=item,
    )

    async with _client(app) as client:
        overview = await client.get(f"/api/release-stages/{stage.id}/overview")
        decisions = await client.get(
            "/api/management-decisions",
            params={"release_stage_id": str(stage.id)},
        )
        decision = await client.get(
            f"/api/management-decisions/{decision_repo.decision.id}"
        )
        link = await client.post(
            f"/api/backlog-items/{item.id}/rfi-links",
            json={"rfi_task_id": str(uuid4())},
        )

    for response in (overview, decisions, decision, link):
        assert response.status_code == 200, response.text
