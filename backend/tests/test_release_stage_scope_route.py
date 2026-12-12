"""Роут-тесты пакета Г9: отказ СОД по области этапа приходит `409`, не «сбой».

Вынесены в отдельный модуль от `test_release_stage_section_scope.py`, потому что
поднимают роутер и заводят `enforce_ownership` заглушкой — то есть попадают под
метрику долга `test_auth_test_utils_debt.py`. Изоляция владельца в этих кейсах
не измеряется (проверяется форма ответа `409` и текст для человека), поэтому
модуль явно внесён в реестр долга, как соседние `test_spine_routes.py` /
`test_spine_k0_routes.py`. Сервисные правила области (что уходит в груз, что нет)
проверяются без роутера в `test_release_stage_section_scope.py`.
"""

from __future__ import annotations

from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_release_stage_repo,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import SpinePayloadRejectedError
from backend.src.domain.value_objects.enums import SpineCallStatus, UserRole
from backend.src.domain.value_objects.release_stage_scope import (
    SectionScopeOutcome,
    unknown_sections_message,
)
from backend.src.domain.value_objects.spine import K1PushResult, K2PushResult


class _StageRepoStub:
    async def get(self, stage_id):
        return object()


class _K2SyncStub:
    """Сервис синхронизации, отдающий заранее заданный результат К2."""

    def __init__(self, k2: K2PushResult) -> None:
        self.k2 = k2

    async def push_backlog_items(self, stage_id, **kwargs):
        return K1PushResult(status=SpineCallStatus.OK, external_ids=["gip-backlog-1"])

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        return self.k2


class _RejectedStub:
    """Сервис, который пробрасывает отказ схемы — как до пакета Г9."""

    async def push_backlog_items(self, stage_id, **kwargs):
        raise SpinePayloadRejectedError("bad payload")

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        raise SpinePayloadRejectedError("bad payload")


def _app(sync_service: object) -> FastAPI:
    from backend.src.adapters.api.access import enforce_ownership

    app = FastAPI()
    app.include_router(router)
    user = User(id=uuid4(), name="Test", role=UserRole.GIP)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[enforce_ownership] = lambda: None
    app.dependency_overrides[get_release_stage_repo] = lambda: _StageRepoStub()
    app.dependency_overrides[get_spine_sync_service] = lambda: sync_service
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
async def test_route_200_unchanged_when_scope_sent():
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
async def test_route_other_codes_keep_previous_mapping():
    """`422`/`403`-путь не задет: прежний маппинг ошибок спайна работает."""
    async with _client(_app(_RejectedStub())) as client:
        response = await client.post(
            f"/api/release-stages/{uuid4()}/sync", json={"contracts": ["K2"]}
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "ошибка контура спайна"
