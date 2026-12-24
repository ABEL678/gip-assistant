"""Роут-тесты pull К0-a/К0-b (ред. 2.1 §3, живой прогон 12.12.2026).

Проверяется то, чего не было до правки: у зеркала состава разделов нет
штатного HTTP-триггера, поэтому pull запускался скриптом. Здесь — контракт
триггеров: права (ГИП/ADMIN + членство в проекте для К0-a), маппинг исходов
применения в HTTP (`ok`/`duplicate` → 200, `not_found` → 404, `rejected` →
422, `unavailable` → 503) и отсутствие UUID/токена в ответах.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL, enforce_ownership
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_project_member_repo,
    get_project_repo,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ObjectType,
    ObjectTypeSource,
    SpineContract,
    UserRole,
)
from backend.src.domain.value_objects.spine_mirror import (
    K0PresetPullResult,
    K0PresetSection,
    K0PresetSnapshot,
    K0SectionsPullResult,
)
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_NOT_FOUND,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    PULL_STATUS_UNAVAILABLE,
)

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)


def _user(role: UserRole) -> User:
    return User(id=uuid4(), name="Test", role=role, organization_id=_ORG)


#: Организация акторов и проектов этих кейсов (G-B07: NULL → отказ).
_ORG = uuid4()


async def _empty_session():
    """Сессия-заглушка: репозитории и сервис подменены, БД не нужна."""
    yield None


def _sections_result(status: str = PULL_STATUS_OK) -> K0SectionsPullResult:
    return K0SectionsPullResult(
        status=status,
        project_code="PRJ-1",
        object_type=ObjectType.RESIDENTIAL if status != PULL_STATUS_NOT_FOUND else None,
        object_type_source=(
            ObjectTypeSource.SOD if status == PULL_STATUS_OK else None
        ),
        stage="PD" if status == PULL_STATUS_OK else None,
        stage_changed=False,
        created=2 if status == PULL_STATUS_OK else 0,
        diagnostics=[] if status == PULL_STATUS_OK else ["причина отказа"],
        payload_version="k0-sections-v1.abc123abc123",
    )


def _preset_result(status: str = PULL_STATUS_OK) -> K0PresetPullResult:
    preset = (
        K0PresetSnapshot(
            preset_key="P:linear",
            stage="P",
            object_type=ObjectType.LINEAR,
            template="PD_87",
            payload_version="k0-preset-v1.abc123abc123",
            sections=[
                K0PresetSection(code="ПЗ", name="Пояснительная записка", order=1)
            ],
        )
        if status == PULL_STATUS_OK
        else None
    )
    return K0PresetPullResult(
        status=status,
        preset=preset,
        diagnostics=[] if status == PULL_STATUS_OK else ["отказ"],
        payload_version="k0-preset-v1.abc123abc123" if preset else None,
    )


class _SyncStub:
    """`SpineSyncService` только с pull К0 (сеть не участвует)."""

    def __init__(self, sections=None, preset=None, *, exc: Exception | None = None):
        self.sections = sections
        self.preset = preset
        self.exc = exc
        self.section_calls: list[str] = []
        self.preset_calls: list[tuple[str, str]] = []

    async def pull_sections(self, project_code: str):
        self.section_calls.append(project_code)
        if self.exc is not None:
            raise self.exc
        return self.sections

    async def pull_presets(self, stage: str, object_type):
        self.preset_calls.append((stage, str(object_type)))
        if self.exc is not None:
            raise self.exc
        return self.preset


class _ProjectRepoStub:
    """Проект существует только под своим кодом; `None` — «нет такого»."""

    def __init__(self, code: str = "PRJ-1", *, known: bool = True) -> None:
        self.code = code
        self.known = known
        self.id = uuid4()

    async def get_by_code(self, code: str):
        if not self.known or code != self.code:
            return None
        return SimpleNamespace(
            id=self.id, code=self.code, organization_id=_ORG
        )

    async def get_by_id(self, project_id):
        return SimpleNamespace(
            id=project_id, code=self.code, organization_id=_ORG
        )

    async def get_id_by_code(self, code: str):
        """Нужен разбору дефекта стадии (`access._project_by_code`, S-3)."""
        return self.id if self.known and code == self.code else None

    async def get_organization_id(self, project_id):
        return _ORG


class _MemberRepoStub:
    """Членство актора в проекте: `None` — отказ по изоляции (fail-closed)."""

    def __init__(self, member: bool = True) -> None:
        self.member = member

    async def get_by_project_and_user(self, project_id, user_id):
        if not self.member:
            return None
        return SimpleNamespace(project_id=project_id, user_id=user_id)


def _app(
    user: User | None,
    service: _SyncStub,
    *,
    project_repo: _ProjectRepoStub | None = None,
    member: bool = True,
) -> FastAPI:
    """Приложение спайна с **живым** гвардом изоляции.

    Подменяются только актор, сессия и репозитории, которые читает гвард:
    код проекта приходит **путём** (`/api/spine/projects/{project_code}/…`),
    поэтому владельца разрешает `enforce_ownership` (ветка `project_code`).
    """
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[get_project_repo] = lambda: (
        project_repo or _ProjectRepoStub()
    )
    app.dependency_overrides[get_project_member_repo] = lambda: (
        _MemberRepoStub(member)
    )
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_spine_sync_service] = lambda: service
    register_spine_exception_handlers(app)
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


def test_guard_is_not_stubbed():
    """Мета-тест: гвард изоляции не заглушён (иначе негативы фиктивны)."""
    app = _app(_user(UserRole.GIP), _SyncStub(_sections_result()))
    assert enforce_ownership not in app.dependency_overrides


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_without_jwt_401():
    service = _SyncStub(_sections_result())
    app = _app(None, service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 401
    assert service.section_calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_non_gip_403():
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.OBSERVER), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 403
    assert service.section_calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_unknown_project_404_without_call():
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service, project_repo=_ProjectRepoStub(known=False))
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 404
    assert service.section_calls == []


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize("code,expected", [("PRJ-1", 200), ("FOREIGN", 404)])
async def test_k0_sections_isolation_by_project_code(code, expected):
    """Изоляция К0-a по коду проекта **в адресе** (вариант A).

    Пара «свой код → 200 / чужой код → 404»: положительный кейс падает, если
    отказа начнут отдавать всем; негативный — если доменная политика
    `ensure_access` перестанет отказывать. Неизвестный код гвард отдаёт тем
    же телом `NOT_FOUND_DETAIL`, что и чужой, — по ответу нельзя отличить
    «нет проекта» от «проект чужой» (правило П-3).

    **Что этот кейс не доказывает** (аудит 15.12.2026, MAJOR-1): изоляцию
    именно гварда — тот же `404` отдаёт вторая линия обработчика
    (`_project_by_code_for_access` + `_ensure_project_access`), поэтому кейс
    зелёный при снятом гвардском резолве `project_code`. Гвард доказывает
    `test_k0_sections_guard_alone_decides_by_project_code` ниже.
    """
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            f"/api/spine/projects/{code}/pull/k0-sections",
            json={"project_code": code},
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.section_calls == []
    else:
        assert service.section_calls == ["PRJ-1"]


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize("code,expected", [("PRJ-1", 200), ("FOREIGN", 404)])
async def test_k0_sections_guard_alone_decides_by_project_code(
    monkeypatch, code, expected
):
    """Изоляцию К0-a даёт **гвард**: вторая линия обработчика нейтрализована.

    Аудит 15.12.2026 (MAJOR-1): негатив выше держит вторая линия
    (`_project_by_code_for_access` + `_ensure_project_access`), поэтому снятие
    гвардского резолва `project_code` (мутация M1a) его не роняло. Здесь вторая
    линия — пропуск любого кода и no-op-проверка: `404` на чужой код может
    дать только `enforce_ownership`. При отключённой ветке `project_code`
    в гварде чужой код получает `200` и вызов СОД — кейс падает.
    """
    from backend.src.adapters.api.routes import spine as spine_routes

    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service)

    async def _pass_any_code(project_code, user, project_repo, member_repo):
        return SimpleNamespace(id=uuid4(), code=project_code)

    async def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr(
        spine_routes, "_project_by_code_for_access", _pass_any_code
    )
    monkeypatch.setattr(spine_routes, "_ensure_project_access", _noop)

    async with _client(app) as client:
        response = await client.post(
            f"/api/spine/projects/{code}/pull/k0-sections",
            json={"project_code": code},
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.section_calls == []
    else:
        assert service.section_calls == ["PRJ-1"]


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    "member,expected",
    [(True, 200), (False, 404)],
    ids=["member", "no-membership"],
)
async def test_k0_sections_isolation_by_body_membership(member, expected):
    """Доступ к К0-a решает членство в проекте; отказ — до вызова СОД.

    Ловушка прежнего кейса (`test_k0_sections_without_membership_404`):
    докстринг заявлял «изоляция по членству», а проверялся только код 404 —
    такой кейс зеленел и на 404 «нет такого проекта», и от чужой причины.
    Здесь пара «участник проходит / чужой получает 404» из **одного** набора
    данных: положительный кейс падает, если отказа начнут отдавать всем,
    негативный — если снять защиту. Тело `NOT_FOUND_DETAIL` отличает отказ
    изоляции от прочих 404, а `section_calls` доказывает, что защита
    срабатывает раньше вызова СОД.

    Граница после смены адресации (вариант A): код проекта приходит **путём**,
    поэтому отказ на чужой проект даёт уже router-level гвард
    (`enforce_ownership` → `_project_by_code`), а `_ensure_project_access` в
    обработчике остаётся второй линией. Кейс не различает, какая из двух
    линий отказала намеренно: обе обязаны отвечать `404` с тем же телом.
    """
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service, member=member)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.section_calls == []
    else:
        assert service.section_calls == ["PRJ-1"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_ok_200_without_uuid():
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["contract"] == SpineContract.K0.value
    assert body["created"] == 2
    assert body["object_type"] == ObjectType.RESIDENTIAL.value
    # Признаки СОД аддитивны (§3.1): стадия проекта и происхождение типа
    # объекта — плоские значения, UUID в ответе по-прежнему нет.
    assert body["object_type_source"] == ObjectTypeSource.SOD.value
    assert body["stage"] == "PD"
    assert body["stage_changed"] is False
    assert _UUID_RE.findall(response.text) == []
    assert service.section_calls == ["PRJ-1"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_duplicate_200_and_unknown_type_null():
    """Повтор применения — 200 `duplicate`; неизвестный тип — `null`, не строка."""
    result = _sections_result(PULL_STATUS_DUPLICATE)
    result.object_type = None
    app = _app(_user(UserRole.GIP), _SyncStub(result))
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "duplicate"
    assert body["object_type"] is None


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_not_found_maps_404():
    """404 от СОД — отдельный исход `not_found`, а не 422 «отказ данных»."""
    app = _app(_user(UserRole.GIP), _SyncStub(_sections_result(PULL_STATUS_NOT_FOUND)))
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 404
    assert response.json()["status"] == PULL_STATUS_NOT_FOUND


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_rejected_maps_422():
    app = _app(_user(UserRole.GIP), _SyncStub(_sections_result(PULL_STATUS_REJECTED)))
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == PULL_STATUS_REJECTED
    assert body["diagnostics"]


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_unavailable_maps_503_without_diagnostics():
    """Недоступность — 503 с фиксированным текстом: причина живёт в журнале."""
    app = _app(_user(UserRole.GIP), _SyncStub(_sections_result(PULL_STATUS_UNAVAILABLE)))
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections", json={"project_code": "PRJ-1"}
        )
    assert response.status_code == 503
    body = response.json()
    assert body == {"detail": "СОД недоступен: повторите позже"}
    assert "причина отказа" not in response.text


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_sections_body_code_mismatch_path_400():
    """Два разных периметра в одном запросе — `400`, а не тихий выбор одного.

    Адрес авторитетен (вариант A, R1): поле `project_code` в теле осталось
    ради уже развёрнутых клиентов и допускается только как копия кода из
    пути. Расхождение — ошибка вызова, а не повод выбрать «какой-нибудь»
    проект; СОД при этом не вызывается.
    """
    service = _SyncStub(_sections_result())
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/projects/PRJ-1/pull/k0-sections",
            json={"project_code": "OTHER"},
        )
    assert response.status_code == 400, response.text
    assert service.section_calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_presets_ok_200_with_sections():
    service = _SyncStub(preset=_preset_result())
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k0-presets",
            json={"stage": "P", "object_type": "linear"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["preset_key"] == "P:linear"
    assert body["template"] == "PD_87"
    assert [row["code"] for row in body["sections"]] == ["ПЗ"]
    assert body["sections"][0]["note"] is None
    assert _UUID_RE.findall(response.text) == []
    assert service.preset_calls == [("P", "linear")]


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_presets_non_gip_403():
    service = _SyncStub(preset=_preset_result())
    app = _app(_user(UserRole.GROUP_LEAD), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k0-presets",
            json={"stage": "P", "object_type": "linear"},
        )
    assert response.status_code == 403
    assert service.preset_calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_presets_unknown_pair_is_400():
    """Тип объекта вне контракта — ошибка вызова (400), а не ответа СОД."""
    service = _SyncStub(exc=ValueError("object_type вне контракта"))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k0-presets",
            json={"stage": "P", "object_type": "bridge"},
        )
    assert response.status_code == 400


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_presets_rejected_maps_422():
    service = _SyncStub(preset=_preset_result(PULL_STATUS_REJECTED))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k0-presets",
            json={"stage": "P", "object_type": "linear"},
        )
    assert response.status_code == 422
    assert response.json()["status"] == PULL_STATUS_REJECTED


@pytest.mark.asyncio(loop_scope="function")
async def test_k0_presets_unavailable_maps_503():
    service = _SyncStub(preset=_preset_result(PULL_STATUS_UNAVAILABLE))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            "/api/spine/pull/k0-presets",
            json={"stage": "P", "object_type": "linear"},
        )
    assert response.status_code == 503
    assert response.json() == {"detail": "СОД недоступен: повторите позже"}
