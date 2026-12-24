"""Роут-тесты пакета Г9: отказ СОД по области этапа приходит `409`, не «сбой».

Вынесены в отдельный модуль от `test_release_stage_section_scope.py`, потому что
поднимают роутер. Историческая причина выноса — общий хелпер
`apply_auth_overrides` (заглушка `enforce_ownership`): так модуль попадал под
метрику долга `test_auth_test_utils_debt.py`. Долг №1, батч 5 (ветка
`fix/gip-isolation-batch5`) эту причину снял: гвард здесь **живой**,
подменяются только актор, сессия и репозитории, которые он читает. Изоляция
проверяется парными кейсами («участник → 200» и «чужой → 404 с телом
`NOT_FOUND_DETAIL`») на обеих ветках гварда модуля: `stage_id` и
`decision_id`. Сервисные правила области (что уходит в груз, что нет)
по-прежнему проверяются без роутера в `test_release_stage_section_scope.py`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL, enforce_ownership
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_management_decision_service,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import SpinePayloadRejectedError
from backend.src.domain.value_objects.enums import (
    ReleaseStageStatus,
    SpineCallStatus,
    StageType,
    UserRole,
)
from backend.src.domain.value_objects.release_stage_scope import (
    EXTERNAL_ID_MISMATCH_MESSAGE,
    SectionScopeOutcome,
    unknown_sections_message,
)
from backend.src.domain.value_objects.spine import K1PushResult, K2PushResult
from backend.tests.auth_test_utils import (
    DEFAULT_ORG,
    PERMISSIVE_MEMBERSHIP,
    empty_session,
    member_repo_stub,
    project_repo_stub,
)


def _stage(project_id=None) -> ReleaseStage:
    """Этап, который читает гвард (`access.stage_for_access` → `stage_repo.get`)."""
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


class _StageRepoStub:
    """Репозиторий этапа: типизированная сущность, а не `object()`.

    Гвард читает у результата `project_id`, поэтому заглушка обязана отдавать
    доменную сущность — иначе решение о доступе не вычислить.
    """

    def __init__(self, stage: ReleaseStage | None = None) -> None:
        self.stage = stage or _stage()

    async def get(self, stage_id):
        return self.stage


class _DecisionRepoStub:
    """Репозиторий решений этапа: гвард читает проект по `decision.project_id`."""

    def __init__(self, decision: SimpleNamespace | None = None) -> None:
        self.decision = decision or SimpleNamespace(id=uuid4(), project_id=uuid4())

    async def get(self, decision_id):
        return self.decision


class _K2SyncStub:
    """Сервис синхронизации, отдающий заранее заданный результат К2."""

    def __init__(self, k2: K2PushResult) -> None:
        self.k2 = k2

    async def push_backlog_items(self, stage_id, **kwargs):
        return K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        return self.k2


class _DecisionServiceStub:
    """Сервис решений: `send` уже вызвал К1/К2 и вернул их результаты.

    Второй путь отправки К2 (`POST /management-decisions/{id}/send`) получает
    `K2PushResult` из того же доменного сервиса, что и `/release-stages/{id}/sync`
    (`ManagementDecisionService.send()` → `push_release_stage_calendar`).
    """

    def __init__(self, k1: K1PushResult, k2: K2PushResult) -> None:
        self.k1 = k1
        self.k2 = k2

    async def get(self, decision_id):
        return object()

    async def send(self, decision_id, user):
        decision = SimpleNamespace(status=SimpleNamespace(value="sent"))
        return self.k1, self.k2, decision


class _RejectedStub:
    """Сервис, который пробрасывает отказ схемы — как до пакета Г9."""

    async def push_backlog_items(self, stage_id, **kwargs):
        raise SpinePayloadRejectedError("bad payload")

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        raise SpinePayloadRejectedError("bad payload")


def _app(
    sync_service: object,
    decision_service: object | None = None,
    *,
    member_scope=PERMISSIVE_MEMBERSHIP,
    stage: ReleaseStage | None = None,
    decision: SimpleNamespace | None = None,
) -> FastAPI:
    """Приложение спайна с **живым** гвардом изоляции."""
    app = FastAPI()
    app.include_router(router)
    user = User(
        id=uuid4(), name="Test", role=UserRole.GIP, organization_id=DEFAULT_ORG
    )
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = empty_session
    app.dependency_overrides[deps.get_project_repo] = project_repo_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_release_stage_repo] = lambda: (
        _StageRepoStub(stage)
    )
    app.dependency_overrides[deps.get_management_decision_repo] = lambda: (
        _DecisionRepoStub(decision)
    )
    app.dependency_overrides[get_spine_sync_service] = lambda: sync_service
    if decision_service is not None:
        app.dependency_overrides[get_management_decision_service] = (
            lambda: decision_service
        )
    register_spine_exception_handlers(app)
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_route_409_explains_unknown_sections():
    """Роут отдаёт `409` с текстом про К0-a и полным списком кодов."""
    k2 = K2PushResult(
        status=SpineCallStatus.FAILED,
        external_ids=["gip-stage-1"],
        outcome=SectionScopeOutcome.UNKNOWN_SECTIONS.value,
        message=unknown_sections_message(["ЭОМ", "ПОД"]),
        unknown_section_codes=["ЭОМ", "ПОД"],
        diagnostics=["СОД не нашёл в составе разделы области этапа: ЭОМ, ПОД"],
    )
    async with _client(_app(_K2SyncStub(k2))) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync", json={"contracts": ["K1", "K2"]}
        )

    assert response.status_code == 409, response.text
    body = response.json()
    assert body["outcome"] == SectionScopeOutcome.UNKNOWN_SECTIONS.value
    assert body["unknown_section_codes"] == ["ЭОМ", "ПОД"]
    assert "К0-a" in body["message"]
    assert body["k2_status"] == SpineCallStatus.FAILED.value
    # Отказ СОД по факту состава — не «в очереди»: ничего не положено.
    assert body["status"] == "rejected"
    # Очередь: это не недоставка — повторять из очереди нельзя (§8 Г9).
    assert body["outbox_ids"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_route_200_unchanged_without_refusal():
    """Обычная синхронизация остаётся `200` с прежним телом."""
    k2 = K2PushResult(status=SpineCallStatus.OK, external_ids=["gip-stage-1"])
    async with _client(_app(_K2SyncStub(k2))) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync", json={"contracts": ["K2"]}
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["outcome"] is None
    assert body["message"] is None
    assert body["unknown_section_codes"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_decision_send_409_explains_the_refusal():
    """Второй путь К2 отдаёт `409` с исходом, а не «уйдёт из очереди» (M2)."""
    k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
    k2 = K2PushResult(
        status=SpineCallStatus.FAILED,
        external_ids=["gip-stage-1"],
        outcome=SectionScopeOutcome.EXTERNAL_ID_MISMATCH.value,
        message=EXTERNAL_ID_MISMATCH_MESSAGE,
    )
    service = _DecisionServiceStub(k1, k2)
    async with _client(_app(_RejectedStub(), service)) as client:
        response = await client.post(
            f"/api/management-decisions/{uuid4()}/send"
        )

    assert response.status_code == 409, response.text
    body = response.json()
    assert body["outcome"] == SectionScopeOutcome.EXTERNAL_ID_MISMATCH.value
    assert body["message"] == EXTERNAL_ID_MISMATCH_MESSAGE
    # Ни «ok», ни «queued»: в очередь ничего не положено, причина названа.
    assert body["status"] == "rejected"
    assert body["outbox_ids"] == []


@pytest.mark.asyncio(loop_scope="function")
async def test_decision_send_failure_without_outbox_is_not_queued():
    """Неуспех без строки в `spine_outbox` — `failed`, а не «в очереди» (M2)."""
    k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
    k2 = K2PushResult(status=SpineCallStatus.FAILED, external_ids=["gip-stage-1"])
    service = _DecisionServiceStub(k1, k2)
    async with _client(_app(_RejectedStub(), service)) as client:
        response = await client.post(
            f"/api/management-decisions/{uuid4()}/send"
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "failed", body
    assert body["outbox_ids"] == []
    assert body["outcome"] is None


@pytest.mark.asyncio(loop_scope="function")
async def test_decision_send_with_outbox_is_queued():
    """«В очереди» говорится только тогда, когда очередь действительно есть."""
    k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
    k2 = K2PushResult(
        status=SpineCallStatus.FAILED,
        external_ids=["gip-stage-1"],
        outbox_id=uuid4(),
    )
    service = _DecisionServiceStub(k1, k2)
    async with _client(_app(_RejectedStub(), service)) as client:
        response = await client.post(
            f"/api/management-decisions/{uuid4()}/send"
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "queued"
    assert len(body["outbox_ids"]) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_route_other_codes_keep_previous_mapping():
    """`422`/`403`-путь не задет: прежний маппинг ошибок спайна работает."""
    async with _client(_app(_RejectedStub())) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync", json={"contracts": ["K2"]}
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "ошибка контура спайна"


# ============================================================
# Изоляция этапа и решения в спайне (долг №1, батч 5)
# ============================================================


def test_guard_is_not_stubbed():
    """Защита от повторной тихой заглушки гварда (долг №1).

    Кейс падает, если кто-то снова наденет общий хелпер-заглушку или снимет
    гвард с роутера спайна: тогда изоляционные кейсы снова ничего не докажут.
    """
    app = _app(_K2SyncStub(K2PushResult(status=SpineCallStatus.OK)))

    assert enforce_ownership not in app.dependency_overrides
    router_guards = {item.dependency for item in router.dependencies}
    assert enforce_ownership in router_guards, (
        "роутер спайна потерял гвард изоляции: изоляционные кейсы модуля "
        "перестанут что-либо доказывать"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_foreign_stage_and_decision_404():
    """Чужой этап не синхронизируется, чужое решение не отправляется: 404.

    Строки существуют (фейки гварда отдают этап и решение), сервисы готовы
    ответить `200`, поэтому при снятой защите кейс получает 200 и падает — он
    измеряет именно отказ гварда, а не отсутствие объекта.
    """
    project_id = uuid4()
    stage = _stage(project_id=project_id)
    decision = SimpleNamespace(id=uuid4(), project_id=project_id)
    k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
    k2 = K2PushResult(status=SpineCallStatus.OK, external_ids=["gip-stage-1"])
    app = _app(
        _K2SyncStub(k2),
        _DecisionServiceStub(k1, k2),
        member_scope=uuid4(),
        stage=stage,
        decision=decision,
    )

    async with _client(app) as client:
        synced = await client.post(
            f"/api/release-stages/{stage.id}/sync", json={"contracts": ["K2"]}
        )
        sent = await client.post(f"/api/management-decisions/{decision.id}/send")

    for response in (synced, sent):
        assert response.status_code == 404, response.text
        assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_member_stage_and_decision_200():
    """Участник проекта синхронизирует этап и отправляет решение — позитив."""
    project_id = uuid4()
    stage = _stage(project_id=project_id)
    decision = SimpleNamespace(id=uuid4(), project_id=project_id)
    k1 = K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])
    k2 = K2PushResult(status=SpineCallStatus.OK, external_ids=["gip-stage-1"])
    app = _app(
        _K2SyncStub(k2),
        _DecisionServiceStub(k1, k2),
        member_scope=project_id,
        stage=stage,
        decision=decision,
    )

    async with _client(app) as client:
        synced = await client.post(
            f"/api/release-stages/{stage.id}/sync", json={"contracts": ["K2"]}
        )
        sent = await client.post(f"/api/management-decisions/{decision.id}/send")

    for response in (synced, sent):
        assert response.status_code == 200, response.text
