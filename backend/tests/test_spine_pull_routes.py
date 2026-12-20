"""Роут-тесты pull К3/К4/К5 (шаг 5.3, тесты 30–35).

Адресация — вариант A (ветка `feat/spine-address-ownership`, долг №1):
периметр назван **в пути** (`/api/spine/projects/{project_code}/pull/k{3,4,5}`),
поэтому изоляцию решает router-level гвард `enforce_ownership` (ветка
`project_code`), а обработчик остаётся второй линией. Гвард здесь **живой**:
подменяются только актор, сессия и репозитории, которые он читает.

Доказательство изоляции — парные кейсы: «свой код → 200» и «чужой код → 404 с
телом `NOT_FOUND_DETAIL`, сервис не вызван».

**Граница доказательства названа явно (аудит 15.12.2026, MAJOR-1/MAJOR-2).**
Парные кейсы на живом приложении падают при мутации `ensure_access` → `None`
(доменная политика), но **не** падают, если снять только гвардский резолв
`project_code` (`access.enforce_ownership`): тот же `404` отдаёт вторая линия
обработчика (`routes/spine.py:_project_by_code_for_access` +
`_ensure_project_access`). Поэтому изоляцию **гварда** доказывают отдельно:

* `test_guard_alone_decides_by_project_code` — вторая линия нейтрализована
  `monkeypatch`, `404` на чужой код может дать только гвард (падает при M1a);
* `test_project_by_code_resolver_direct` — прямой вызов резолвера гварда
  (`access._project_by_code`): чужой код без членства → `404`
  `NOT_FOUND_DETAIL`, участник → проект (падает при снятом `ensure_access`
  внутри резолвера).

R2 («этап ∈ проект адреса») доказывает `test_pull_stage_of_other_project_404_member_of_both`:
актор — участник **обоих** проектов, поэтому отказать может только сверка
`stage.project_id != project.id` (падает при M2). Старый кейс
`test_pull_stage_of_other_project_404` этого не доказывал: в нём актор не
участник проекта этапа, и отказ приходил из `_ensure_stage_access`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException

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
from backend.src.domain.ports.spine_port import (
    SpineNotFoundError,
    SpinePayloadRejectedError,
    SpineUnavailableError,
)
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

    `any_project=True` — актор участник **любого** проекта: так проверяется
    R2-инвариант «этап ∈ проект адреса» (MAJOR-2): при членстве в обоих
    проектах отказать «чужому этапу» может только сверка в обработчике, а не
    проверка членства.
    """

    def __init__(self, project_id, *, member: bool = True, any_project: bool = False) -> None:
        self.project_id = project_id
        self.member = member
        self.any_project = any_project

    async def get_by_project_and_user(self, project_id, user_id):
        if not self.member:
            return None
        if not self.any_project and project_id != self.project_id:
            return None
        return SimpleNamespace(project_id=project_id, user_id=user_id)


def _app(
    user: User | None,
    service: _PullStub,
    *,
    member: bool = True,
    member_any: bool = False,
    stage_project_id: UUID | None = None,
) -> FastAPI:
    """Приложение спайна с **живым** гвардом изоляции.

    `stage_project_id` позволяет отдать этап чужого проекта: тогда адрес
    «свой код + чужой этап» обязан дать 404 (R2). `member_any` — актор
    участник любого проекта (сценарий MAJOR-2). `app.state.project_id` —
    id проекта из адреса: нужен кейсам, подменяющим вторую линию обработчика.
    """
    app = FastAPI()
    app.include_router(router)
    project = _ProjectRepoStub(user.id if user is not None else uuid4())
    app.state.project_id = project.id
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[get_project_repo] = lambda: project
    app.dependency_overrides[get_project_member_repo] = lambda: _MemberRepoStub(
        project.id, member=member, any_project=member_any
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
    если доменная политика `ensure_access` перестанет отказывать (мутация
    `ensure_access` → `None`). Тело `NOT_FOUND_DETAIL` отличает отказ
    изоляции от прочих 404, а `calls` доказывает, что отказ происходит раньше
    вызова СОД.

    **Что этот кейс не доказывает** (аудит 15.12.2026, MAJOR-1): изоляцию
    именно гварда. Тот же `404` приходит и от второй линии обработчика,
    поэтому кейс зелёный при снятом гвардском резолве `project_code` (M1a).
    Гвард доказывают `test_guard_alone_decides_by_project_code` и
    `test_project_by_code_resolver_direct` ниже.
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
@pytest.mark.parametrize("code,expected", [(CODE, 200), ("FOREIGN", 404)])
async def test_guard_alone_decides_by_project_code(monkeypatch, code, expected):
    """Изоляцию даёт **гвард**: вторая линия обработчика нейтрализована.

    Аудит 15.12.2026 (MAJOR-1): негативы на живом приложении держит вторая
    линия (`_project_by_code_for_access` + `_ensure_project_access`), поэтому
    снятие гвардского резолва `project_code` (мутация M1a) их не роняло.
    Здесь вторая линия заменена пропуском любого кода и no-op-проверкой:
    отказ на чужой код может дать **только** `enforce_ownership`.
    При отключённой ветке `project_code` в гварде чужой код получает `200`
    и вызов СОД — кейс падает.
    """
    from backend.src.adapters.api.routes import spine as spine_routes

    service = _PullStub(_result("K3"))
    app = _app(_user(UserRole.GIP), service)

    async def _pass_any_code(project_code, user, project_repo, member_repo):
        # Адрес разрешён «как есть»: периметр не проверяется (вторая линия off).
        return SimpleNamespace(id=app.state.project_id, code=project_code)

    async def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr(
        spine_routes, "_project_by_code_for_access", _pass_any_code
    )
    monkeypatch.setattr(spine_routes, "_ensure_project_access", _noop)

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
async def test_project_by_code_resolver_direct():
    """Прямой вызов резолвера гварда: чужой код без членства → 404.

    Аудит 15.12.2026 (MAJOR-1), вторая половина: `access._project_by_code` —
    тело гвардской ветки `project_code`, и его контракт проверяется без
    приложения: участник получает проект, не-участник — `404` с телом
    `NOT_FOUND_DETAIL` (тот же ответ, что «проекта нет»). Кейс падает, если из
    резолвера убрать доменную политику (`ensure_access`) или проверку
    непустого кода.
    """
    from backend.src.adapters.api.access import _project_by_code

    user = _user(UserRole.GIP)
    project_repo = _ProjectRepoStub(user.id)
    member_repo = _MemberRepoStub(project_repo.id, member=True)

    project = await _project_by_code(CODE, user, project_repo, member_repo)
    assert project.id == project_repo.id
    assert project.code == CODE

    member_repo.member = False
    with pytest.raises(HTTPException) as err:
        await _project_by_code(CODE, user, project_repo, member_repo)
    assert err.value.status_code == 404
    assert err.value.detail == NOT_FOUND_DETAIL

    # Неразрешимый адрес — тот же отказ (тихий fail-open на пустом коде).
    with pytest.raises(HTTPException) as err:
        await _project_by_code("FOREIGN", user, project_repo, member_repo)
    assert err.value.status_code == 404
    assert err.value.detail == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_project_by_code_resolver_duplicate_code_409():
    """Дубли кода в БД — явный `409`, а не «первая подходящая строка» (MAJOR-4).

    `projects.code` уникален (`uq_projects_code`, миграция `a4d5e6f7b8c9`), но
    если на данных дубли всё же есть, репозиторий поднимает
    `DuplicateProjectCodeError`, а резолвер гварда отказывает `409`: иначе
    гвард проверил бы членство не в том проекте, который назван адресом.
    Кейс падает, если вернуть тихий `.first()` в репозитории (тогда доступа
    нет только у не-участника, а участник чужого кода получил бы проект).
    """
    from backend.src.adapters.api.access import _project_by_code
    from backend.src.domain.entities.project import DuplicateProjectCodeError

    user = _user(UserRole.GIP)

    class _DuplicateRepoStub(_ProjectRepoStub):
        async def get_by_code(self, code):
            raise DuplicateProjectCodeError(code)

        async def get_id_by_code(self, code):
            raise DuplicateProjectCodeError(code)

    repo = _DuplicateRepoStub(user.id)
    member_repo = _MemberRepoStub(repo.id, member=True)  # участник — и тот же отказ

    with pytest.raises(HTTPException) as err:
        await _project_by_code(CODE, user, repo, member_repo)
    assert err.value.status_code == 409
    assert NOT_FOUND_DETAIL not in err.value.detail


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_stage_of_other_project_404():
    """R2: «свой код + чужой этап» — 404, адрес обязан называть периметр.

    Гвард такой запрос пропускает (актор — участник проекта из адреса),
    отказ даёт сверка «этап ∈ проект адреса» в обработчике: тот же `404` с
    телом `NOT_FOUND_DETAIL`, что и у несуществующего этапа, — иначе адрес
    сообщал бы о существовании чужой строки (П-3).

    Здесь актор **не** участник проекта этапа, поэтому отказ может дать и
    `_ensure_stage_access`. Чистую сверку R2 доказывает
    `test_pull_stage_of_other_project_404_member_of_both` (MAJOR-2).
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
@pytest.mark.parametrize(
    "own_stage,expected",
    [(False, 404), (True, 200)],
    ids=["foreign-stage-404", "own-stage-200"],
)
async def test_pull_stage_of_other_project_404_member_of_both(
    own_stage, expected
):
    """R2-инвариант «этап ∈ проект адреса» — актор участник **обоих** проектов.

    Аудит 15.12.2026 (MAJOR-2): в прежнем кейсе отказ приходил из проверки
    членства в проекте этапа, поэтому снятие сверки `stage.project_id !=
    project.id` (мутация M2) suite не роняло. Здесь `_MemberRepoStub`
    отдаёт членство на любой проект, этап принадлежит проекту **B**, адрес —
    код проекта **A**: `404` с телом `NOT_FOUND_DETAIL` и без вызова СОД
    может дать только сверка. Парный позитив («этап проекта из адреса» →
    `200`) держит кейс от вырождения в «404 на всё».
    """
    service = _PullStub(_result("K3"))
    app = _app(
        _user(UserRole.GIP),
        service,
        member_any=True,
        stage_project_id=None if own_stage else uuid4(),
    )
    stage_id = uuid4()
    async with _client(app) as client:
        response = await client.post(
            _path("k3"), json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == NOT_FOUND_DETAIL
        assert service.calls == []
    else:
        assert service.calls == [stage_id]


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
@pytest.mark.parametrize("contract", ["k3", "k4", "k5"])
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        # §2.3: 404 СОД (неизвестный этап) -> SpineNotFoundError -> общий
        # нейтральный маппинг SpineError (502), не 200 и не 202.
        (SpineNotFoundError("HTTP 404 not_found: token=leak-me"), 502),
        # §2.3: 400 СОД (негодный release_stage_external_id) -> 400.
        (
            SpinePayloadRejectedError(
                "HTTP 400 validation_error: token=leak-me"
            ),
            400,
        ),
    ],
    ids=["sod-404-unknown-stage", "sod-400-bad-param"],
)
async def test_pull_sod_404_400_mapped_not_success(contract, exc, expected):
    """404/400 на pull К3–К5: отказ, а не «данных нет»; текст ошибки не течёт."""
    service = _PullStub(exc=exc)
    stage_id = uuid4()
    app = _app(_user(UserRole.GIP), service)
    async with _client(app) as client:
        response = await client.post(
            _path(contract), json={"release_stage_id": str(stage_id)}
        )
    assert response.status_code == expected, response.text
    # Инвариант §6.2: `str(exc)` (и токен в нём) в тело ответа не попадает.
    assert "leak-me" not in response.text
    assert response.json() == {"detail": "ошибка контура спайна"}
    assert service.calls == [stage_id]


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
