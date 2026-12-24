"""Задание сверху ГИП → СОД (пакет Г11, контракт ред. 2.5 §3.7).

Проверяется контракт **исходящего** потока: ровно один объект на вызов,
поля строго по §3.7, отсутствие внутренних UUID в грузе, разбор всех ответов
СОД в человеческие исходы (`applied`/`duplicate`/`409 value_already_set`/
`409 idempotency_conflict`/`422`/`403`/`404`) и повтор, который не создаёт
второго задания.

Плюс правки по аудиту Г11 (14.12.2026):
- **B1** — повтор без изменения намерения отправляет **тот же** груз
  (включая `assigned_at`) и потому становится `duplicate`, а не `409`
  (тест `…repeat_after_lost_response…`), а изменённое основание даёт новое
  задание (`…different_reason_is_new_assignment…`);
- **M1** — два вида `409` различаются и по-разному объясняются человеку
  (тесты через настоящий адаптер `SpineClient` с конвертом §2.2);
- **M2** — `2xx` без понятного статуса не гасит следующий повтор
  (`…unexpected_2xx_does_not_silence_repeat…`).

Стиль — как у остальных роут-тестов спайна: `httpx.AsyncClient` +
`ASGITransport`, без `TestClient` (AGENTS.md: FastAPI 0.143 + middleware).
Сеть не участвует: транспорт СОД подменён записывающим портом либо
`httpx.MockTransport` внутри настоящего `SpineClient`.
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
from backend.src.adapters.db.repositories.spine_assignment_repo import (
    SqlAlchemySpineAssignmentRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.spine.client import SpineClient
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
from backend.tests.spine_test_utils import seed_project as _seed_project

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)
_EXTERNAL_ID_RE = re.compile(r"^gip-assign-[0-9a-f]{16}$")

#: Организация теста (G-B07): актор и проект — в одной организации, иначе
#: `_ensure_project_access` откажет (NULL → fail-closed).
_ORG_ID = uuid4()


@pytest.fixture(autouse=True)
async def _test_organization(spine_session):
    """Организация для проекта и актора: SAVEPOINT-фикстура откатит её сама."""
    from backend.src.adapters.db.models.organization import (
        Organization as OrganizationModel,
    )

    spine_session.add(OrganizationModel(id=_ORG_ID, name="spine-assignment-org"))
    await spine_session.flush()
    yield


async def seed_project(session, code: str | None = None):
    """Проект теста в организации `_ORG_ID` (обёртка над общим seed-хелпером)."""
    project = await _seed_project(session, code=code)
    project.organization_id = _ORG_ID
    session.add(project)
    await session.flush()
    return project

#: Момент решения в тестах — фиксированный, чтобы payload был проверяем.
_NOW = datetime(2026, 12, 15, 9, 30, tzinfo=UTC)

#: Момент «следующего нажатия»: другой, чтобы доказать, что `assigned_at`
#: берётся из записи задания, а не пересчитывается.
_LATER = datetime(2026, 12, 15, 9, 35, tzinfo=UTC)


class _CapturingPort(SpinePort):
    """Порт СОД, записывающий исходящие грузы и отдающий заданный ответ."""

    def __init__(self, response: SpineResponse | None = None) -> None:
        self.requests: list[SpineRequest] = []
        self.response = response if response is not None else ok_applied()

    async def send(self, request: SpineRequest) -> SpineResponse:
        self.requests.append(request)
        return self.response


class _Clock:
    """Часы теста: каждое обращение сдвигает момент (проверка заморозки)."""

    def __init__(self, *moments: datetime) -> None:
        self._moments = list(moments) or [_NOW]
        self.calls = 0

    def __call__(self) -> datetime:
        moment = self._moments[min(self.calls, len(self._moments) - 1)]
        self.calls += 1
        return moment


class _MemberRepo:
    """Членство актора в проекте (иначе политика отказывает, fail-closed)."""

    async def get_by_project_and_user(self, project_id, user_id):
        return SimpleNamespace(project_id=project_id, user_id=user_id)


class _CapturingTransport:
    """`httpx.MockTransport`-обработчик: отдаёт заданный ответ, помнит запросы."""

    def __init__(self, status_code: int, body: dict | None) -> None:
        self.status_code = status_code
        self.body = body
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status_code, json=self.body)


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


def conflict_envelope(
    *,
    code: str,
    reason: str | None = None,
    current_value: str | None = None,
    human: str = "расхождение факта",
) -> dict:
    """Конверт ошибок §2.2 ровно в том виде, в каком его отдаёт С14."""
    details: dict[str, object] = {}
    if reason is not None:
        details["reason"] = reason
    if current_value is not None:
        details["current_value"] = current_value
    return {
        "status": "error",
        "code": code,
        "error": human,
        "details": details,
    }


async def _no_sleep(_: float) -> None:  # pragma: no cover - задержек нет
    return None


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


def _service(session, port: SpinePort, clock: _Clock | None = None):
    """Сервис задания на реальных репозиториях тестовой сессии."""
    return SpineAssignmentService(
        assignment_repo=SqlAlchemySpineAssignmentRepository(session),
        call_service=SpineCallService(
            port=port, log_repo=SqlAlchemySpineCallLogRepository(session)
        ),
        now=clock or (lambda: _NOW),
    )


def _app(
    session,
    user: User,
    port: SpinePort,
    *,
    clock: _Clock | None = None,
) -> FastAPI:
    """Приложение с реальными репозиториями тестовой сессии и мок-портом СОД."""
    service = _service(session, port, clock)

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
    return User(
        id=uuid4(),
        name="Иванов Иван Иванович",
        role=UserRole.GIP,
        organization_id=_ORG_ID,
    )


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
    """Другое основание — другое решение: новый external_id, новый вызов.

    Уточнение по аудиту Г11 (B1): новый `external_id` — это **новый** факт
    задания, он не переиспользует замороженный груз прежнего и в сеть уходит
    вторым вызовом (а не гасится как «уже применено»).
    """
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
    assert second.json()["sent"] is True, "новое задание уходит в сеть"
    assert second.json()["outcome"] == AssignmentOutcome.APPLIED.value
    assert len(port.requests) == 2
    assert (
        port.requests[0].payload["reason"]
        != port.requests[1].payload["reason"]
    )
    # Записи фактов разные: у каждого задания свой замороженный груз.
    repo = SqlAlchemySpineAssignmentRepository(spine_session)
    first_fact = await repo.get(first.json()["external_id"])
    second_fact = await repo.get(second.json()["external_id"])
    assert first_fact is not None and second_fact is not None
    assert first_fact.external_id != second_fact.external_id
    assert first_fact.payload_version == first.json()["payload_version"]


# ----------------------------------------------------------------------
# B1: повтор после недоставленного ответа — тот же груз, а не 409
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_repeat_after_lost_response_reuses_frozen_payload(
    spine_session, gip_user
):
    """Ответ потерян → повтор уходит с **тем же** грузом и даёт `duplicate`.

    Раньше `assigned_at` считался заново на каждый вызов: тот же
    `external_id` с другим `payload_hash` давал `409 idempotency_conflict`,
    который человек видел как ложное «в СОД уже задано другое значение».
    """
    project = await seed_project(spine_session)
    clock = _Clock(_NOW, _LATER)
    # Первая отправка: СОД не ответил (таймаут/обрыв).
    port = _CapturingPort(error_response(503, "upstream timeout"))
    app = _app(spine_session, gip_user, port, clock=clock)
    body = {
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "Раздел отсутствует в справочнике",
    }

    first = await _post(app, project.code, body)
    assert first.status_code == 503
    assert first.json()["outcome"] == AssignmentOutcome.UNAVAILABLE.value

    # Второе нажатие: СОД уже применил первое задание и отвечает duplicate.
    port.response = ok_duplicate()
    second = await _post(app, project.code, body)

    assert second.status_code == 200, "повтор — не конфликт"
    data = second.json()
    assert data["outcome"] == AssignmentOutcome.DUPLICATE.value
    assert data["ok"] is True
    assert data["sent"] is True, "незакрытое задание повторяется в сеть"
    for forbidden in ("расхождение", "409", "другое значение"):
        assert forbidden not in data["message"].lower()

    assert len(port.requests) == 2
    assert port.requests[0].payload == port.requests[1].payload, (
        "повтор отправляет байт-в-байт тот же груз"
    )
    # Момент решения зафиксирован первым обращением, хотя часы уже ушли.
    assert port.requests[1].payload["assigned_at"] == "2026-12-15T09:30:00Z"
    assert port.requests[0].call_key == port.requests[1].call_key
    assert port.requests[0].payload_version == port.requests[1].payload_version


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_frozen_fact_is_single_row(spine_session, gip_user):
    """Повтор не создаёт вторую запись задания — факт у задания один."""
    project = await seed_project(spine_session)
    clock = _Clock(_NOW, _LATER)
    port = _CapturingPort(error_response(503, "upstream timeout"))
    app = _app(spine_session, gip_user, port, clock=clock)
    body = {
        "kind": "object_type",
        "value": "residential",
        "reason": "В СОД тип объекта не задан",
    }

    first = await _post(app, project.code, body)
    port.response = ok_applied()
    second = await _post(app, project.code, body)

    external_id = first.json()["external_id"]
    assert second.json()["external_id"] == external_id
    repo = SqlAlchemySpineAssignmentRepository(spine_session)
    fact = await repo.get(external_id)
    assert fact is not None
    assert fact.outcome == AssignmentOutcome.APPLIED
    assert fact.assigned_at.isoformat().startswith("2026-12-15T09:30")
    assert fact.payload["assigned_at"] == "2026-12-15T09:30:00Z"
    assert fact.payload_version == port.requests[0].payload_version


# ----------------------------------------------------------------------
# M1: два вида 409 различимы (через настоящий адаптер с конвертом §2.2)
# ----------------------------------------------------------------------


def _client_with(transport: _CapturingTransport) -> SpineClient:
    """Настоящий `SpineClient` с подменённым транспортом (конверт §2.2)."""
    return SpineClient(
        base_url="https://sod.test",
        api_token="test-api-token",
        scopes=None,
        enabled=True,
        max_attempts=1,
        backoff_jitter=0.0,
        transport=httpx.MockTransport(transport),
        sleep=_no_sleep,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_value_already_set_shows_current_value(
    spine_session, gip_user
):
    """`409 state_conflict` + `details.current_value` — «в СОД уже задано …»."""
    project = await seed_project(spine_session)
    transport = _CapturingTransport(
        409,
        conflict_envelope(
            code="state_conflict",
            reason="value_already_set",
            current_value="industrial",
            human="в проекте уже задан тип объекта",
        ),
    )
    app = _app(spine_session, gip_user, _client_with(transport))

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
    assert "разберите расхождение" in data["message"]
    assert "industrial" in data["message"], (
        "человеку показано, какое значение уже задано (details.current_value)"
    )
    assert "уже отправлялось" not in data["message"]


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_idempotency_conflict_is_not_discrepancy(
    spine_session, gip_user
):
    """`409 idempotency_conflict` — другой текст: «это задание уже уходило»."""
    project = await seed_project(spine_session)
    transport = _CapturingTransport(
        409,
        conflict_envelope(
            code="idempotency_conflict",
            human="та же версия с другим payload_hash",
        ),
    )
    app = _app(spine_session, gip_user, _client_with(transport))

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

    assert response.status_code == 409
    data = response.json()
    assert data["outcome"] == AssignmentOutcome.IDEMPOTENCY_CONFLICT.value
    assert data["ok"] is False
    assert "уже отправлялось" in data["message"]
    assert "разберите расхождение" not in data["message"], (
        "второй вид 409 нельзя объяснять как расхождение значений"
    )
    assert "сверьте состав проекта" in data["message"].lower()


# ----------------------------------------------------------------------
# M2: 2xx с непонятным телом не гасит повтор как «уже применено»
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_unexpected_2xx_does_not_silence_repeat(
    spine_session, gip_user
):
    """`200` без `status` — честный 502, и повтор **уходит в сеть** снова."""
    project = await seed_project(spine_session)
    port = _CapturingPort(_response(200, {"ok": True}))
    app = _app(spine_session, gip_user, port)
    body = {
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "Раздел отсутствует в справочнике",
    }

    first = await _post(app, project.code, body)
    assert first.status_code == 502
    assert first.json()["outcome"] == AssignmentOutcome.UNEXPECTED.value

    second = await _post(app, project.code, body)
    assert second.status_code == 502
    assert second.json()["outcome"] == AssignmentOutcome.UNEXPECTED.value
    assert second.json()["outcome"] != AssignmentOutcome.DUPLICATE.value, (
        "неподтверждённый успех не должен превращаться в «уже применено»"
    )
    assert len(port.requests) == 2, "повтор обязан уйти в сеть"
    assert port.requests[0].payload == port.requests[1].payload


@pytest.mark.asyncio(loop_scope="function")
async def test_assignment_requires_gip_role(spine_session):
    """Не ГИП и не администратор — 403 до любого вызова СОД."""
    project = await seed_project(spine_session)
    user = User(
        id=uuid4(),
        name="Наблюдатель",
        role=UserRole.OBSERVER,
        organization_id=_ORG_ID,
    )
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


# ----------------------------------------------------------------------
# S4: перечень типов объекта в UI не расходится с доменом
# ----------------------------------------------------------------------

#: Пары `{ value: "…", label: "…" }` из `OBJECT_TYPE_OPTIONS` (frontend).
_OBJECT_TYPE_OPTION_RE = re.compile(
    r'\{\s*value:\s*"([^"]+)",\s*label:\s*"[^"]*"\s*\}'
)


def test_frontend_object_type_options_match_domain():
    """`OBJECT_TYPE_OPTIONS` фронтенда == `ObjectType` домена (аудит Г11, S4).

    Перечень типов объекта живёт в трёх местах (домен ГИП, `OBJECT_TYPE_CHOICES`
    СОД, список в UI). Совпадение с СОД проверяется контрактом, а дрейф списка
    в UI до сих пор не ловился ничем: опция, которой нет в домене, дошла бы до
    человека и дала 422 после заполнения формы.
    """
    from pathlib import Path

    from backend.src.domain.value_objects.enums import ObjectType

    source = (
        Path(__file__).resolve().parents[2]
        / "frontend"
        / "src"
        / "api"
        / "assignmentApi.ts"
    )
    assert source.exists(), f"нет файла перечня типов объекта: {source}"
    text = source.read_text(encoding="utf-8")
    block = text.split("OBJECT_TYPE_OPTIONS", 1)
    assert len(block) == 2, "в assignmentApi.ts нет экспорта OBJECT_TYPE_OPTIONS"
    values = _OBJECT_TYPE_OPTION_RE.findall(block[1])
    assert values, "не удалось разобрать OBJECT_TYPE_OPTIONS"
    assert values == [t.value for t in ObjectType], (
        "перечень типов объекта в UI разошёлся с доменом: "
        f"frontend={values}, домен={[t.value for t in ObjectType]}"
    )
