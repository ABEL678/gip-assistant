"""Задание сверху ГИП → СОД (пакет Г11, контракт ред. 2.5 §3.7).

Проверяется контракт **исходящего** потока: ровно один объект на вызов,
поля строго по §3.7, отсутствие внутренних UUID в грузе, разбор всех ответов
СОД в человеческие исходы (`applied`/`duplicate`/`409 value_already_set`/
`422`/`403`/`404`) и повтор, который не создаёт второго задания.

Стиль — как у остальных роут-тестов спайна: `httpx.AsyncClient` +
`ASGITransport`, без `TestClient` (AGENTS.md: FastAPI 0.143 + middleware).
Сеть не участвует: транспорт СОД подменён записывающим портом.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_db_session,
    get_project_member_repo,
    get_project_repo,
    get_spine_assignment_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpinePort,
    SpineRequest,
    SpineResponse,
)
from backend.src.domain.services.spine_assignment_service import (
    SpineAssignmentService,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    UserRole,
)
from backend.src.domain.value_objects.spine_assignment import (
    ASSIGNMENT_PATH_TEMPLATE,
    ASSIGNMENT_SCHEMA,
    AssignmentOutcome,
)
from backend.tests.spine_test_utils import seed_project

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)
_EXTERNAL_ID_RE = re.compile(r"^gip-assign-[0-9a-f]{16}$")

#: Момент решения в тестах — фиксированный, чтобы payload был проверяем.
_NOW = datetime(2026, 12, 15, 9, 30, tzinfo=UTC)


class _CapturingPort(SpinePort):
    """Порт СОД, записывающий исходящие грузы и отдающий заданный ответ."""

    def __init__(self, response: SpineResponse | None = None) -> None:
        self.requests: list[SpineRequest] = []
        self.response = response if response is not None else ok_applied()

    async def send(self, request: SpineRequest) -> SpineResponse:
        self.requests.append(request)
        return self.response


class _MemberRepo:
    """Членство актора в проекте (иначе политика отказывает, fail-closed)."""

    async def get_by_project_and_user(self, project_id, user_id):
        return SimpleNamespace(project_id=project_id, user_id=user_id)


def ok_applied(applied_value: str | None = None) -> SpineResponse:
    body: dict[str, object] = {
        "status": "applied",
        "accepted": True,
        "payload_version": ASSIGNMENT_SCHEMA,
    }
    if applied_value is not None:
        body["applied_value"] = applied_value
    return _response(200, body)


def ok_duplicate() -> SpineResponse:
    return _response(200, {"status": "duplicate", "accepted": False})


def error_response(status_code: int, text: str = "sod error") -> SpineResponse:
    return _response(status_code, None, error=f"HTTP {status_code} {text}")


def _response(
    status_code: int, body: dict | None, error: str | None = None
) -> SpineResponse:
    ok = error is None
    return SpineResponse(
        final_status=SpineCallStatus.OK if ok else SpineCallStatus.FAILED,
        http_status=status_code,
        body=body if ok else None,
        error=error,
        attempts=[
            SpineAttempt(
                status=SpineCallStatus.OK if ok else SpineCallStatus.FAILED,
                http_status=status_code,
                duration_ms=4,
                error=error,
            )
        ],
    )


def _app(session, user: User, port: _CapturingPort) -> FastAPI:
    """Приложение с реальными репозиториями тестовой сессии и мок-портом СОД."""
    log_repo = SqlAlchemySpineCallLogRepository(session)
    service = SpineAssignmentService(
        log_repo=log_repo,
        call_service=SpineCallService(port=port, log_repo=log_repo),
        now=lambda: _NOW,
    )

    async def _session_override():
        # Транзакцию и откат держит фикстура `spine_session`: коммит здесь
        # вынес бы данные теста за savepoint.
        yield session

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db_session] = _session_override
    app.dependency_overrides[get_current_user] = lambda: user
    # `enforce_ownership` НЕ подменяется: маршрут задания несёт `project_code`
    # (не UUID), гвард его не сопоставляет (fail-open), а членство роут
    # проверяет сам — `_project_by_code_for_access` + `_ensure_project_access`.
    # Живой гвард держит долг реестра `GUARD_STUB_MODULES` нулевым.
    app.dependency_overrides[get_project_repo] = lambda: (
        SqlAlchemyProjectRepository(session)
    )
    app.dependency_overrides[get_project_member_repo] = lambda: _MemberRepo()
    app.dependency_overrides[get_spine_assignment_service] = lambda: service
    register_spine_exception_handlers(app)
    return app


def _url(project_code: str) -> str:
    return f"/api/spine/projects/{project_code}/assignments"


async def _post(app: FastAPI, project_code: str, body: dict) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        return await client.post(_url(project_code), json=body)


@pytest.fixture
def gip_user() -> User:
    return User(id=uuid4(), name="Иванов Иван Иванович", role=UserRole.GIP)


# ----------------------------------------------------------------------
# Успех: поля строго по §3.7, один объект на вызов
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_section_payload_matches_contract(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике, требуется по заданию",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.APPLIED.value
    assert data["ok"] is True
    assert data["sent"] is True
    assert _EXTERNAL_ID_RE.match(data["external_id"])

    assert len(port.requests) == 1, "один вызов — одно задание (§3.7)"
    request = port.requests[0]
    assert request.contract is SpineContract.K6
    assert request.method == "POST"
    assert request.path == ASSIGNMENT_PATH_TEMPLATE.format(
        project_code=project.code
    )
    assert request.payload == {
        "external_id": data["external_id"],
        "project_code": project.code,
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "Раздел отсутствует в справочнике, требуется по заданию",
        "initiator_label": gip_user.name,
        "assigned_at": "2026-12-15T09:30:00Z",
        "payload_version": ASSIGNMENT_SCHEMA,
    }
    # Одно задание — один объект: в грузе нет списков и состава проекта.
    assert not any(
        isinstance(value, (list, tuple)) for value in request.payload.values()
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_object_type_has_no_name(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "object_type",
            "value": "residential",
            "reason": "В СОД тип объекта не задан, задаёт ГИП",
        },
    )

    assert response.status_code == 200
    payload = port.requests[0].payload
    assert payload["kind"] == "object_type"
    assert payload["value"] == "residential"
    assert "name" not in payload, "name — только для kind=section (§3.7)"


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_payload_has_no_internal_uuids(
    spine_session, gip_user
):
    """UUID ГИП наружу не уходят: автор — отображаемое имя (§1.1, §3.7)."""
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "МК-1",
            "name": "Марка вне набора",
            "reason": "Требуется по заданию на проектирование",
        },
    )
    assert response.status_code == 200

    raw = json.dumps(port.requests[0].payload, ensure_ascii=False)
    assert _UUID_RE.search(raw) is None, f"UUID в грузе задания: {raw}"
    assert str(gip_user.id) not in raw
    assert str(project.id) not in raw
    assert port.requests[0].payload["initiator_label"] == gip_user.name
    # И в ответе ГИП внутренних UUID нет (идентификатор обмена — external_id).
    assert _UUID_RE.search(response.text) is None


# ----------------------------------------------------------------------
# Разбор ответов СОД
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_duplicate_from_sod_is_success(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_duplicate())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.DUPLICATE.value
    assert data["ok"] is True
    assert "повтор не создал новой записи" in data["message"]


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_conflict_is_discrepancy_not_failure(
    spine_session, gip_user
):
    """409 — расхождение факта: 409 + человеческий текст, не «сбой сети»."""
    project = await seed_project(spine_session)
    port = _CapturingPort(error_response(409, "value_already_set"))
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "object_type",
            "value": "public",
            "reason": "В СОД тип объекта не задан",
        },
    )

    assert response.status_code == 409
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.VALUE_ALREADY_SET.value
    assert data["ok"] is False
    assert "разберите расхождение" in data["message"]
    for forbidden in ("недоступ", "сбой связи", "повторите позже"):
        assert forbidden not in data["message"].lower()


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_reason_required_without_reason(
    spine_session, gip_user
):
    """422 без основания — отказ до сети, понятная причина."""
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "   ",
        },
    )

    assert response.status_code == 422
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.REASON_REQUIRED.value
    assert data["ok"] is False
    assert "основани" in data["message"]
    assert port.requests == [], "без основания задание не уходит в СОД"


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_sod_422_shows_reason(spine_session, gip_user):
    """422 от СОД (не про основание) — показываем причину, не глотаем."""
    project = await seed_project(spine_session)
    port = _CapturingPort(
        error_response(422, "payload_rejected: unknown object_type")
    )
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "object_type",
            "value": "linear",
            "reason": "Тип объекта задаёт ГИП",
        },
    )

    assert response.status_code == 422
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.REJECTED.value
    assert "Причина" in data["message"]


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_403_without_scope(spine_session, gip_user):
    """403 — у токена нет scope `project:assign`; человеку сказано, что делать."""
    project = await seed_project(spine_session)
    port = _CapturingPort(error_response(403, "forbidden"))
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )

    assert response.status_code == 403
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.FORBIDDEN.value
    assert "project:assign" in data["message"]


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_404_project_missing_in_sod(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(error_response(404, "not_found"))
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )

    assert response.status_code == 404
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.NOT_FOUND.value
    assert "не найден в СОД" in data["message"]


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_unknown_project_code_is_404(
    spine_session, gip_user
):
    """Проекта нет в ГИП: задание не уходит, кода чужого проекта не видно."""
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        "НЕТ-ТАКОГО-КОДА",
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )

    assert response.status_code == 404
    assert port.requests == []


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_unavailable_and_unexpected(
    spine_session, gip_user
):
    """503 при сбое связи и 502 при непонятном 200 — тихого успеха нет."""
    project = await seed_project(spine_session)
    body = {
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "Раздел отсутствует в справочнике",
    }

    port = _CapturingPort(error_response(503, "unavailable"))
    app = _app(spine_session, gip_user, port)
    response = await _post(app, project.code, body)
    assert response.status_code == 503
    assert response.json()["outcome"] == AssignmentOutcome.UNAVAILABLE.value

    port = _CapturingPort(_response(200, {"ok": True}))
    app = _app(spine_session, gip_user, port)
    response = await _post(app, project.code, body)
    assert response.status_code == 502
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.UNEXPECTED.value
    assert data["ok"] is False


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_invalid_object_type_not_sent(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "object_type",
            "value": "space_station",
            "reason": "Тип объекта задаёт ГИП",
        },
    )

    assert response.status_code == 422
    assert response.json()["outcome"] == AssignmentOutcome.INVALID.value
    assert port.requests == []


# ----------------------------------------------------------------------
# Повтор: одна строка задания, второго вызова нет
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_repeat_does_not_create_new_assignment(
    spine_session, gip_user
):
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)
    body = {
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "Раздел отсутствует в справочнике",
    }

    first = await _post(app, project.code, body)
    second = await _post(app, project.code, body)

    assert first.status_code == 200
    assert second.status_code == 200
    first_data, second_data = first.json(), second.json()
    assert first_data["external_id"] == second_data["external_id"]
    assert second_data["outcome"] == AssignmentOutcome.DUPLICATE.value
    assert second_data["sent"] is False, "повтор не уходит в сеть"
    assert len(port.requests) == 1, "второго задания не создано"

    log_repo = SqlAlchemySpineCallLogRepository(spine_session)
    rows = await log_repo.list_recent(50, contract=SpineContract.K6)
    ok_rows = [r for r in rows if r.status == SpineCallStatus.OK]
    skipped_rows = [
        r for r in rows if r.status == SpineCallStatus.SKIPPED
    ]
    assert len(ok_rows) == 1, "у задания ровно одна успешная отправка"
    assert len(skipped_rows) == 1, "повтор записан как «уже применено»"


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_different_reason_is_new_assignment(
    spine_session, gip_user
):
    """Другое основание — другое решение: новый external_id, новый вызов."""
    project = await seed_project(spine_session)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, gip_user, port)

    first = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )
    second = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Требуется по отдельному заданию на проектирование",
        },
    )

    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["external_id"] != second.json()["external_id"]
    assert len(port.requests) == 2


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_requires_gip_role(spine_session):
    """Не ГИП и не администратор — 403 до любого вызова СОД."""
    project = await seed_project(spine_session)
    user = User(id=uuid4(), name="Наблюдатель", role=UserRole.OBSERVER)
    port = _CapturingPort(ok_applied())
    app = _app(spine_session, user, port)

    response = await _post(
        app,
        project.code,
        {
            "kind": "section",
            "value": "ТХ",
            "name": "Технологические решения",
            "reason": "Раздел отсутствует в справочнике",
        },
    )

    assert response.status_code == 403
    assert port.requests == []
