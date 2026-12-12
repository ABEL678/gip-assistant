"""Роут-тесты pull К3/К4/К5 (шаг 5.3, тесты 30–35).

Адресация — вариант A (ветка `feat/spine-address-ownership`, долг №1):
периметр назван **в пути** (`/api/spine/projects/{project_code}/pull/k{3,4,5}`),
поэтому изоляцию решает router-level гвард `enforce_ownership` (ветка
`project_code`), а обработчик остаётся второй линией. Гвард здесь **живой**:
подменяются только актор, сессия и репозитории, которые он читает.

Доказательство изоляции — парные кейсы: «свой код → 200» и «чужой код → 404 с
телом `NOT_FOUND_DETAIL`, сервис не вызван». Плюс отдельный кейс R2 («свой код
+ чужой этап → 404»): адрес обязан называть периметр этапа, иначе он перестаёт
быть адресом. Мутации M1/M3 (снятый резолв владельца по коду, подменённый
`project_code`) роняют именно негативы — см. `_analysis/gip_spine_addressing_impl.md`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
)
from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_project_member_repo,
    get_project_repo,
    get_release_stage_repo,
    get_spine_sync_service,
)
from backend.src.adapters.api.errors import register_spine_exception_handlers
from backend.src.adapters.api.routes.spine import router
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.value_objects.enums import UserRole
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    K3PullResult,
    K4PullResult,
    K5PullResult,
)

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)

#: Код проекта в адресе pull-маршрута (`project.code` в проде).
CODE = "PRJ-1"


def _user(role: UserRole) -> User:
    return User(id=uuid4(), name="Test", role=role)


def _result(contract: str, status: str = PULL_STATUS_OK):
    kwargs = dict(
        status=status,
        accepted=1 if status == PULL_STATUS_OK else 0,
        duplicates=0,
        diagnostics=[] if status == PULL_STATUS_OK else ["откат версии"],
        payload_version="k3-sets-v1.abc123abc123",
        fetched_at=datetime.now(UTC),
    )
    if contract == "K3":
        return K3PullResult(**kwargs)
    if contract == "K4":
        return K4PullResult(**kwargs)
    return K5PullResult(**kwargs)


class _PullStub:
    def __init__(self, result=None, *, exc: Exception | None = None) -> None:
        self.result = result
        self.exc = exc
        self.calls: list[UUID] = []

    async def _run(self, stage_id):
        self.calls.append(stage_id)
        if self.exc is not None:
            raise self.exc
        return self.result

    async def pull_k3(self, stage_id):
        return await self._run(stage_id)

    async def pull_k4(self, stage_id):
        return await self._run(stage_id)

    async def pull_k5(self, stage_id):
        return await self._run(stage_id)


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


class _StageStub:
    """Этап существует и (по умолчанию) принадлежит проекту из пути."""

    def __init__(self, project_id) -> None:
        self.project_id = project_id

    async def get(self, stage_id):
        return SimpleNamespace(id=stage_id, project_id=self.project_id)

    async def project_id_of(self, stage_id):
        # Нужен разбору дефекта стадии (`access.stage_for_access`).
        return self.project_id


class _ProjectRepoStub:
    """Проект по коду (адрес) и по id; неизвестный код — `None`.

    Гвард идёт по коду из пути (`get_by_code`), обработчик — тем же кодом;
    `get_id_by_code` нужен только разбору дефекта стадии (S-3).
    """

    def __init__(self, owner_id: UUID, *, code: str = CODE) -> None:
        self.owner_id = owner_id
        self.code = code
        self.id = uuid4()

    async def get_by_id(self, project_id):
        return SimpleNamespace(
            id=project_id, code=self.code, owner_user_id=self.owner_id
        )

    async def get_by_code(self, code):
        if code != self.code:
            return None
        return SimpleNamespace(
            id=self.id, code=self.code, owner_user_id=self.owner_id
        )

    async def get_id_by_code(self, code):
        return self.id if code == self.code else None


class _MemberRepoStub:
    """Членство актора: только в **своём** проекте (`project_id` из адреса).

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект, обязан ронять негативные кейсы
    (мутация M3 в записке реализации).
    """

    def __init__(self, project_id, *, member: bool = True) -> None:
        self.project_id = project_id
        self.member = member

    async def get_by_project_and_user(self, project_id, user_id):
        if not self.member or project_id != self.project_id:
            return None
        return SimpleNamespace(project_id=project_id, user_id=user_id)


def _app(
    user: User | None,
    service: _PullStub,
    *,
    member: bool = True,
    stage_project_id: UUID | None = None,
) -> FastAPI:
    """Приложение спайна с **живым** гвардом изоляции.

    `stage_project_id` позволяет отдать этап чужого проекта: тогда адрес
    «свой код + чужой этап» обязан дать 404 (R2).
    """
    app = FastAPI()
    app.include_router(router)
    project = _ProjectRepoStub(user.id if user is not None else uuid4())
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[get_project_repo] = lambda: project
    app.dependency_overrides[get_project_member_repo] = lambda: _MemberRepoStub(
        project.id, member=member
    )
    app.dependency_overrides[get_release_stage_repo] = lambda: _StageStub(
        stage_project_id if stage_project_id is not None else project.id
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


def _path(contract: str, code: str = CODE) -> str:
    """Адрес pull-маршрута: код проекта — в пути (вариант A)."""
    return f"/api/spine/projects/{code}/pull/{contract}"


def test_guard_is_not_stubbed():
    """Мета-тест: приложение собирётся с **живым** гвардом изоляции.

    Без этого кейса возврат заглушки (`dependency_overrides` для
    `enforce_ownership`) сделал бы все негативы ниже фиктивными — ровно тот
    долг, который закрыт сменой адресации.
    """
    app = _app(_user(UserRole.GIP), _PullStub(_result("K3")))
    assert enforce_ownership not in app.dependency_overrides


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k3_without_jwt_401():
    service = _PullStub(_result("K3"))
    app = _app(None, service)
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 401
    assert service.calls == []


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize(
    "role,member,expected",
    [
        (UserRole.OBSERVER, True, 403),
        (UserRole.GIP, False, 404),
        (UserRole.GIP, True, 200),
    ],
    ids=["role-gate-403", "no-membership-404", "member-200"],
)
async def test_pull_k4_access_refusal_source(role, member, expected):
    """Три источника отказа различены; изоляцию даёт гвард, не роль.

    Ловушка прежнего кейса (`test_pull_k4_non_gip_403`): он назывался
    проверкой доступа, а утверждал лишь `403` от **ролевого** гейта — снятие
    изоляции такой кейс не роняло. Здесь один параметризованный набор данных
    различает все три исхода: ниже ГИП — `403` роли (сервис не вызван);
    ГИП без членства в проекте из адреса — `404` с телом `NOT_FOUND_DETAIL`
    **от гварда** (до обработчика и до вызова СОД); ГИП-участник — `200`
    (парный позитив, чтобы «404 на всё» не проходило).
    """
    service = _PullStub(_result("K4"))
    app = _app(_user(role), service, member=member)
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.post(
            _path("k4"), json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == expected, response.text
    if expected == 403:
        # Отказ роли не маскируется под отказ изоляции: тело другое.
        assert response.json()["detail"] != NOT_FOUND_DETAIL
        assert service.calls == []
    elif expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.calls == []
    else:
        assert service.calls == [stage_id]


@pytest.mark.asyncio(loop_scope="function")
@pytest.mark.parametrize("code,expected", [(CODE, 200), ("FOREIGN", 404)])
async def test_pull_k3_isolation_by_project_code(code, expected):
    """Изоляция pull К3 по коду проекта **в адресе** (вариант A).

    Пара «свой код → 200 / чужой код → 404» из одного набора данных:
    положительный кейс падает, если отказа начнут отдавать всем; негативный —
    если снять резолв владельца по коду (мутация M1). Тело
    `NOT_FOUND_DETAIL` отличает отказ изоляции от прочих 404, а `calls`
    доказывает, что гвард срабатывает раньше вызова СОД.
    """
    service = _PullStub(_result("K3"))
    app = _app(_user(UserRole.GIP), service)
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.post(
            _path("k3", code), json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.calls == []
    else:
        assert service.calls == [stage_id]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_stage_of_other_project_404():
    """R2: «свой код + чужой этап» — 404, адрес обязан называть периметр.

    Гвард такой запрос пропускает (актор — участник проекта из адреса),
    отказ даёт сверка «этап ∈ проект адреса» в обработчике: тот же `404` с
    телом `NOT_FOUND_DETAIL`, что и у несуществующего этапа, — иначе адрес
    сообщал бы о существовании чужой строки (П-3).
    """
    service = _PullStub(_result("K3"))
    app = _app(_user(UserRole.GIP), service, stage_project_id=uuid4())
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL
    assert service.calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k5_gip_200_no_uuid():
    service = _PullStub(_result("K5"))
    app = _app(_user(UserRole.GIP), service)
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.post(
            _path("k5"), json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["contract"] == "K5"
    assert _UUID_RE.findall(response.text) == []
    assert service.calls == [stage_id]


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_k3_rejected_422_no_uuid():
    service = _PullStub(_result("K3", PULL_STATUS_REJECTED))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "rejected"
    assert body["diagnostics"]
    assert _UUID_RE.findall(response.text) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_sod_unavailable_503():
    service = _PullStub(exc=SpineUnavailableError("HTTP 500: boom"))
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 503
    assert response.status_code != 202


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_401_is_not_logged():
    """401 отсекается зависимостью до сервиса: журнал не пишется (§2.3)."""
    service = _PullStub(_result("K3"))
    app = _app(None, service)
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(uuid4())}
        )
    assert response.status_code == 401
    assert service.calls == []
