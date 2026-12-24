"""Матрица ролей на границе API: `OBSERVER` не мутирует (гейт R3.1).

Инвариант шага: под `AUTH_GUARDED` **наблюдатель может читать, но не может
менять**. Это тот инвариант, который до сих пор вообще не проверялся: `~200`
роут-тестов идут с заглушённым `enforce_ownership`
(`backend/tests/auth_test_utils.py`), поэтому «зелёный» тест роута ничего не
говорит о правах.

Почему матрица пишется **до** R3.1: изоляция переезжает с
`projects.owner_user_id` на членство в проекте, и у участника появится
членская роль `observer` («чтение проекта», правило П-3 «нет членства — нет
доступа»). Если запись не ограничена ролью, то после переезда наблюдатель
получит запись везде, где гвард пропустил его как участника. Тест фиксирует
требование, а не текущее удобство.

Как измеряется (без БД и без глушения гварда):

* приложение собирается из всех API-роутеров (`routes.__all__`), маршруты
  берутся под `AUTH_GUARDED` — интроспекцией, как в
  `test_route_access_guards.py`;
* `get_current_user` подменяется на `OBSERVER` (не admin), репозитории и
  сервисы — фейки/`AsyncMock`; **`enforce_ownership` не подменяется**: его
  решение — часть измерения;
* проект в фейке принадлежит **самому наблюдателю**, поэтому 403 не может
  прийти от изоляции (`project.owner_user_id != user.id`): любое 403 — это
  именно отказ по роли;
* тело запроса подаётся валидным для маршрутов, где проверка роли стоит в
  теле обработчика (`_require_gip` в `spine.py`): иначе Pydantic ответил бы
  422 раньше и замаскировал отказ.

Что считается результатом:

* `403` — запрос отвергнут (гвард или ролевой гейт);
* всё остальное (`2xx/404/422/500`) — авторизация пропустила запрос, и он
  дошёл до обработчика. `422` в этой матрице — не «кривое тело», а признак
  «зависимости прошли»: FastAPI решает зависимости маршрута (включая
  `AUTH_GUARDED` и ролевые гейты объявленные как зависимости) **раньше**, чем
  валидирует тело. `500` — шум моков (сервис-заглушка не похожа на DTO
  ответа); он тоже означает «пропущен», поэтому в assert'ах ничем не
  отличается от `204`.

## История долга R3.1 и его закрытие

Замер 10.12.2026 (ветка `refactor/roles-model`): из **72** мутирующих кейсов
под `AUTH_GUARDED` наблюдателя отвергали только **11**, и все — либо
`require_admin_on_write` (справочник ГОСТ), либо `_require_gip`
(`release-stages/sync`, `management-decisions/{approve,send,PATCH}`,
`spine/outbox/flush`, `spine/pull/k3..k5`). Остальные **61** запрос проходили
авторизацию: `User.role` на границе API не проверялся нигде, кроме этих мест.

* **Итерация 1** ввела механизм (`ROLE_GUARD` в `access.py` + матрица
  `domain/value_objects/permissions.py`) и закрыла 30 из 61 кейса:
  documents/versions/links/revisions/changes, decisions/norms/links,
  premises/standards.
* **Итерация 2** закрыла остальные **30** кейсов в десяти роутерах: goals,
  entity-types/entities, results, rfis, actions/cross-tasks, projects,
  import (Excel), agents, matrix, tasks.

Итог: `OBSERVER_MUTATION_DEBT` **пуст**, `BASELINE_MUTATION_DEBT = 0`.
Инвариант остался и стал строже: любая новая мутация, которую наблюдатель
пройдёт, — `failure` (`test_no_new_mutation_debt`), а не ещё один xfail.

Отдельно про 31-й кейс `POST /api/backlog-items/{item_id}/rfi-links`: он
числился в долге **не из-за отсутствия проверки**. Гейт у него был всегда —
`_require_gip` в теле обработчика (`routes/release_stages.py`), но пустое
тело давало `422` от Pydantic раньше, чем вызывался обработчик, и отказ по
роли не измерялся. Кейс закрыт `BODY_SAMPLES` (валидное тело), а не правкой
роутера: переезд роутера `release_stages` на матрицу — шаг R2.x, у него свои
действующие гейты.

Механика xfail осталась в модуле, чтобы будущий долг регистрировался так же:

* `xfail` ставится **на каждый кейс поимённо**, в `reason` назван метод, путь
  и задача;
* `strict=True` значит: как только кейс начнёт отдавать 403, тест станет
  `XPASS` и **уронит прогон** — снять маркер молча нельзя, придётся осознанно
  убрать его из реестра и зафиксировать улучшение;
* рост долга запрещён отдельным инвариантом (`test_no_new_mutation_debt`):
  новый маршрут, который наблюдатель проходит, падает как failure, а не
  превращается в xfail.

Почему это не «ослабленный assert»: кейс без маркера обязан отдавать 403
безусловно, а маркер — утверждение «здесь известный дефект, он должен
исчезнуть», проверяемое в обе стороны.
"""

import re
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import enforce_ownership
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
READ_METHODS = frozenset({"GET"})

#: Реестр долга R3.1: маршруты под AUTH_GUARDED, где наблюдатель проходит
#: авторизацию на запись. Каждый пункт — отдельный xfail(strict=True):
#: починили кейс — прогон упадёт на XPASS, и реестр придётся сократить.
#: Список сгруппирован по префиксу пути (домену), чтобы было видно охват.
#:
#: Реестр **пуст** — долг закрыт целиком (61 кейс замера 10.12.2026):
#: итерация 1 закрыла 30 (documents/versions/links/revisions/changes,
#: decisions/norms/links, premises/standards), итерация 2 — остальные 30
#: (goals, entity-types/entities, results, rfis, actions/cross-tasks,
#: projects, import, agents, matrix, tasks), ещё один кейс
#: (`POST /api/backlog-items/{item_id}/rfi-links`) был дефектом измерения, а
#: не доступа: у него всегда был `_require_gip`, но пустое тело давало 422
#: раньше обработчика — теперь тело валидное (`BODY_SAMPLES`).
#:
#: Долг роутеров, у которых есть **свои** действующие гейты (document_types,
#: release_stages, spine), живёт в `test_permission_gate.py`
#: (`ROUTERS_WITHOUT_ROLE_GUARD`) — их переезд на матрицу это R2.x.
OBSERVER_MUTATION_DEBT = frozenset()

#: Число кейсов долга, зафиксированное замером. Рост запрещён, уменьшение —
#: сигнал, что матрицу прав начали вводить: реестр и это число надо обновить.
#: Замер 10.12.2026 — 61 кейс; итерации 1–2 R3.1 закрыли все 61 → 0.
BASELINE_MUTATION_DEBT = 0

# Пользователь матрицы: глобальная роль OBSERVER, не admin (иначе проверять
# нечего — admin разрешено всё). G-B07: пользователь и проект — в одной
# организации, иначе изоляция ответила бы 404 раньше ролевого гейта.
ORG = uuid4()
OBSERVER = User(
    id=uuid4(),
    name="Наблюдатель",
    role=UserRole.OBSERVER,
    organization_id=ORG,
)

# Чтение, закрытое для наблюдателя **по замыслу**: глобальные журналы спайна
# не принадлежат проекту, доступ — ГИП/admin (`_require_gip_or_admin`).
READ_DENIED_BY_DESIGN = {
    ("GET", "/api/spine/call-log"): (
        "глобальный журнал вызовов спайна: доступ ГИП/admin (_require_gip_or_admin)"
    ),
    ("GET", "/api/spine/health"): (
        "health-панель спайна: доступ ГИП/admin (_require_gip_or_admin)"
    ),
}

# Мутирующий HTTP-метод, но **операция чтения**: маршрут объявляет её явно
# (`access.explicit_operation`), потому что метод грубее семантики. Такие
# кейсы измеряются как чтение: наблюдатель их не теряет.
READ_ONLY_POST_CASES = {
    ("POST", "/api/projects/{project_id}/import-excel"): (
        "предпросмотр импорта: разбор xlsx без записи в БД, операция READ "
        "объявлена на эндпоинте (аудит R3.1, F6)"
    ),
}

# Валидное тело для маршрутов, где ролевой гейт стоит в теле обработчика:
# пустое тело дало бы 422 от Pydantic до вызова `_require_gip`, и отказ по
# роли не был бы измерен.
BODY_SAMPLES = {
    ("PATCH", "/api/management-decisions/{decision_id}"): {
        "status": "implemented"
    },
    # Пакет Г11 (§3.7): задание сверху. Ролевой гейт — `require_gip_or_admin`
    # в обработчике, но тело обязательно (Pydantic-модель задания), поэтому
    # без валидного тела 422 пришёл бы раньше гейта и кейс измерял бы
    # валидацию, а не права. Тело валидное по §3.7 — измеряется именно отказ
    # по роли.
    ("POST", "/api/spine/projects/{project_code}/assignments"): {
        "kind": "section",
        "value": "ТХ",
        "name": "Технологические решения",
        "reason": "раздел отсутствует в справочнике",
    },
    # `_require_gip` в обработчике (`routes/release_stages.py`): единственный
    # кейс матрицы, где гейт на запись был и до R3.1, а 422 от пустого тела
    # маскировал его. Роутер `release_stages` на матрицу не переведён (R2.x),
    # поэтому измеряется его собственный гейт — но измеряется честно.
    ("POST", "/api/backlog-items/{item_id}/rfi-links"): {
        "rfi_task_id": str(uuid4())
    },
    # G-B08: гейты стоят в телах обработчиков `release_stages`
    # (`require_operation(CREATE)` для черновика решения и
    # `require_gip_or_admin` для строки плана), а тело обязательно —
    # без валидной заготовки 422 от Pydantic маскировал бы отказ по роли.
    ("POST", "/api/projects/{project_id}/management-decisions"): {
        "release_stage_id": str(uuid4()),
        "formulation": "Матрица ролей: черновик решения",
        "basis": "rule",
    },
    (
        "POST",
        "/api/projects/{project_id}/implementation-plans/{plan_id}/items",
    ): {
        "backlog_item_id": str(uuid4()),
        "plan_start_date": "2026-02-01",
        "plan_end_date": "2026-03-01",
        "man_hours": "10",
        "dod_criteria": ["DoD"],
    },
    # Шаг R2.5: состав проекта. Тело обязательно (Pydantic-модель), и без
    # валидного тела 422 пришёл бы раньше ролевого гейта: кейс измерял бы
    # валидацию, а не права. `role_in_project` — из доменного enum.
    ("POST", "/api/projects/{project_id}/members"): {
        "email": "matrix-member@example.com",
        "role_in_project": "observer",
    },
    ("PATCH", "/api/projects/{project_id}/members/{member_id}"): {
        "role_in_project": "observer"
    },
    # Контракт К0 (ред. 2.1 §3, живой прогон 12.12.2026): тело у триггеров
    # своё, и `release_stage_id`-заготовка давала 422 от Pydantic ещё до
    # `require_gip_or_admin` — кейс измерял бы валидацию, а не права.
    ("POST", "/api/spine/projects/{project_code}/pull/k0-sections"): {
        "project_code": "MATRIX-SPINE"
    },
    ("POST", "/api/spine/pull/k0-presets"): {
        "stage": "P",
        "object_type": "residential",
    },
    ("PATCH", "/api/projects/{project_id}/owner"): {
        "new_owner_id": str(uuid4())
    },
}


def _iter_calls(dependant):
    """Все callables в дереве зависимостей маршрута (рекурсивно)."""
    for dep in dependant.dependencies:
        yield dep.call
        yield from _iter_calls(dep)


def _is_guarded(router, route: APIRoute) -> bool:
    """Маршрут проходит через `AUTH_GUARDED` (router-level или route-level)."""
    if any(call is enforce_ownership for call in _iter_calls(route.dependant)):
        return True
    declared = [
        *getattr(router, "dependencies", []),
        *route.dependencies,
    ]
    return any(
        getattr(dep, "dependency", None) is enforce_ownership for dep in declared
    )


def _guarded_routes() -> list[tuple[object, APIRoute]]:
    pairs = []
    for name in routes_ns.__all__:
        router = getattr(routes_ns, name)
        for route in router.routes:
            if isinstance(route, APIRoute) and _is_guarded(router, route):
                pairs.append((router, route))
    return pairs


def _cases(methods: frozenset[str]) -> list[tuple[str, str]]:
    """Кейсы матрицы: (метод, path) по всем маршрутам под гвардом.

    `READ_ONLY_POST_CASES` — не мутации: они меряются как чтение
    (`_read_cases`), иначе гейт на `READ` выглядел бы проходящим кейсом.
    """
    return sorted(
        {
            (method, route.path)
            for _router, route in _guarded_routes()
            for method in route.methods
            if method in methods
        }
        - set(READ_ONLY_POST_CASES)
    )


def _read_cases() -> list[tuple[str, str]]:
    """Читающие кейсы: `GET` + POST-чтение, объявленное явно."""
    return sorted({*_cases(READ_METHODS), *READ_ONLY_POST_CASES})


def _case_id(case: tuple[str, str]) -> str:
    """Читаемый id кейса: `DELETE /api/premises/{premise_id}` → без пробелов."""
    method, path = case
    return f"{method} {path}"


# ---------- фейки ресурсов и приложение ----------


class _Resource:
    """Универсальный ресурс для веток гварда.

    Гвард идёт по цепочке (`version → document → project`) и для проекта
    требует `Project` с владельцем. Поэтому фейк отдаёт `project_id` матрицы
    на любой запрос, а `project_repo` возвращает настоящий `Project`,
    принадлежащий наблюдателю.
    """

    def __init__(self, project_id: UUID) -> None:
        self.id = uuid4()
        self.project_id = project_id
        self.document_id = uuid4()
        self.revision_id = uuid4()
        self.premise_id = uuid4()
        self.source_document_id = uuid4()
        self.is_rfi = True
        self.owner_user_id = OBSERVER.id
        # `GET /premises/{id}/file` читает `data.get(...)`: у голого AsyncMock
        # это дало бы корутину и RuntimeWarning «never awaited».
        self.data: dict = {}


class _Matrix:
    """Стабильные идентификаторы проекта/этапа одного прогона матрицы."""

    def __init__(self) -> None:
        self.project_id = uuid4()
        self.stage_id = uuid4()
        self.project = Project(
            id=self.project_id,
            name="Проект наблюдателя",
            code="OBS",
            owner_user_id=OBSERVER.id,
            organization_id=ORG,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )


MATRIX = _Matrix()

# Подставляемые значения path-параметров. `code` — не UUID (справочник ГОСТ).
_PATH_SAMPLES = {
    "code": "GOST_R_21_101_2026",
    "project_id": str(MATRIX.project_id),
    "release_stage_id": str(MATRIX.stage_id),
    "stage_id": str(MATRIX.stage_id),
    # Код проекта в адресе спайновских pull-маршрутов (вариант A смены
    # адресации): гвард разрешает владельца по `project_code`, поэтому фейк
    # репозитория проекта обязан отвечать и на `get_by_code`. Значение то же,
    # что в body-заготовке К0-a — иначе роут отверг бы расхождение как 400.
    "project_code": "MATRIX-SPINE",
}


def _url(path: str) -> str:
    """Путь с подставленными значениями: `/api/rfis/{rfi_id}` → UUID."""

    def replace(match: re.Match[str]) -> str:
        name = match.group(1).split(":")[0]
        return _PATH_SAMPLES.get(name, str(uuid4()))

    return re.sub(r"{([^}]+)}", replace, path)


def _repo() -> AsyncMock:
    """Репозиторий-фейк: любой id → ресурс проекта наблюдателя."""
    repo = AsyncMock()
    repo.get_by_id = AsyncMock(side_effect=lambda _id: _Resource(MATRIX.project_id))
    repo.get = AsyncMock(side_effect=lambda _id: _Resource(MATRIX.project_id))
    repo.get_by_guid = AsyncMock(
        side_effect=lambda _id: _Resource(MATRIX.project_id)
    )
    return repo


async def _empty_session():
    """Сессия БД не нужна: все репозитории и сервисы подменены."""
    yield None


def _app() -> FastAPI:
    """Приложение со всеми роутерами, живым гвардом и фейковыми портами."""
    app = FastAPI()
    for name in routes_ns.__all__:
        app.include_router(getattr(routes_ns, name))

    app.dependency_overrides[deps.get_current_user] = lambda: OBSERVER
    app.dependency_overrides[deps.get_db_session] = _empty_session
    # enforce_ownership НЕ подменяется — его решение и есть предмет проверки.
    for name in dir(deps):
        if not name.startswith("get_") or name in (
            "get_current_user",
            "get_db_session",
        ):
            continue
        dependency = getattr(deps, name)
        if not callable(dependency):
            continue
        if name.endswith("_repo"):
            repo = _repo()
            if name == "get_project_repo":
                repo.get_by_id = AsyncMock(
                    side_effect=lambda project_id: (
                        MATRIX.project
                        if str(project_id) == str(MATRIX.project_id)
                        else None
                    )
                )
                # G-B07: ветка `project_code` и проверка дефекта стадии читают
                # проект по коду/организации — фейк отдаёт тот же проект.
                repo.get_by_code = AsyncMock(
                    side_effect=lambda code: (
                        MATRIX.project
                        if code == _PATH_SAMPLES["project_code"]
                        else None
                    )
                )
                repo.get_id_by_code = AsyncMock(
                    side_effect=lambda code: (
                        MATRIX.project_id
                        if code == _PATH_SAMPLES["project_code"]
                        else None
                    )
                )
                repo.get_organization_id = AsyncMock(return_value=ORG)
            app.dependency_overrides[dependency] = _constant(repo)
        else:
            app.dependency_overrides[dependency] = _constant(AsyncMock())
    # Сервис вводных отдаёт ресурс с `data` (см. `_Resource.data`): маршрут
    # скачивания файла иначе получает корутину вместо словаря метаданных.
    premise_service = AsyncMock()
    premise_service.get.return_value = _Resource(MATRIX.project_id)
    app.dependency_overrides[deps.get_premise_service] = _constant(
        premise_service
    )
    return app


_MATRIX_APP: FastAPI | None = None


def _shared_app() -> FastAPI:
    """Одно приложение матрицы на весь модуль: сборка 26 роутеров недёшева.

    Подмены в нём только чтение (`dependency_overrides` не меняются после
    сборки), поэтому делить приложение между тестами безопасно. Тестам,
    которым нужны другие подмены, — отдельная сборка через `_app()`.
    """
    global _MATRIX_APP
    if _MATRIX_APP is None:
        _MATRIX_APP = _app()
    return _MATRIX_APP


def _constant(value):
    """Фабрика зависимости, всегда возвращающей `value`."""

    def factory():
        return value

    return factory


def _query(path: str, route: APIRoute) -> dict[str, str]:
    """Query-параметры владения со значениями из матрицы.

    Подставляются и необязательные (`GET /api/agents/rfi/log` с пустым
    `project_id` отдаёт 403 не-admin'у): матрица описывает участника, который
    читает свой проект, а не безадресный запрос.
    """
    supplied = {
        "project_id": _PATH_SAMPLES["project_id"],
        "release_stage_id": _PATH_SAMPLES["release_stage_id"],
    }
    query = {}
    for field in route.dependant.query_params:
        if field.name not in supplied:
            continue
        if "{" + field.name + "}" in path:
            continue
        query[field.name] = supplied[field.name]
    return query


def _body(method: str, path: str) -> dict | None:
    """Тело запроса: валидная заготовка там, где она нужна для гейта роли."""
    if (method, path) in BODY_SAMPLES:
        return dict(BODY_SAMPLES[(method, path)])
    if (
        path == "/api/management-decisions/{decision_id}"
        or "/pull/" in path
    ):
        return {"release_stage_id": str(MATRIX.stage_id)}
    return {}


async def _call(client: httpx.AsyncClient, method: str, path: str) -> int:
    """Выполнить запрос к матричному приложению и вернуть статус."""
    route = next(
        route
        for _router, route in _guarded_routes()
        if route.path == path and method in route.methods
    )
    response = await client.request(
        method,
        _url(path),
        params=_query(path, route),
        json=_body(method, path),
    )
    return response.status_code


@pytest.fixture
async def observer_client():
    """`AsyncClient` над приложением матрицы (гвард живой, подмены — фейки)."""
    transport = httpx.ASGITransport(
        app=_shared_app(), raise_app_exceptions=False
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client


# ---------- инварианты ----------


async def test_matrix_covers_guarded_routes():
    """Матрица не пустая и покрывает все роутеры под гвардом."""
    mutations = _cases(MUTATING_METHODS)
    reads = _read_cases()
    assert len(mutations) >= 60, (
        f"мутирующих кейсов в матрице {len(mutations)} — обход маршрутов сломан"
    )
    assert len(reads) >= 50, (
        f"читающих кейсов в матрице {len(reads)} — обход маршрутов сломан"
    )
    guarded_routers = {
        name
        for name in routes_ns.__all__
        if any(
            isinstance(route, APIRoute) and _is_guarded(getattr(routes_ns, name), route)
            for route in getattr(routes_ns, name).routes
        )
    }
    assert len(guarded_routers) >= 20, (
        f"под гвардом {len(guarded_routers)} роутеров — мало: "
        f"{sorted(guarded_routers)}"
    )


async def test_guard_is_alive_for_matrix():
    """Гвард в матрице действительно работает (иначе все 403 были бы фикцией).

    Нет проекта в репозитории — 404 от гварда; так проверяется, что приложение
    матрицы не «глушит» `enforce_ownership` и что фейки репозиториев доходят
    до ветки гварда.
    """
    app = _app()
    app.dependency_overrides[deps.get_project_repo] = _constant(
        AsyncMock(get_by_id=AsyncMock(return_value=None))
    )
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(f"/api/projects/{uuid4()}")
        assert response.status_code == 404, response.text
        response = await client.get(f"/api/release-stages/{uuid4()}/overview")
        assert response.status_code == 404, response.text
    app.dependency_overrides.clear()


def _mutation_params() -> list:
    """Кейсы матрицы: долг R3.1 помечается `xfail(strict=True)` поимённо."""
    params = []
    for case in _cases(MUTATING_METHODS):
        method, path = case
        if case not in OBSERVER_MUTATION_DEBT:
            params.append(case)
            continue
        params.append(
            pytest.param(
                case,
                marks=pytest.mark.xfail(
                    strict=True,
                    reason=(
                        f"долг R3.1: {method} {path} — в API нет ролевой матрицы "
                        "на запись, наблюдатель проходит авторизацию; после "
                        "введения прав (R3.1) кейс обязан отдавать 403, тогда "
                        "xfail снимается и XPASS не должен случаться"
                    ),
                ),
            )
        )
    return params


@pytest.mark.parametrize("case", _mutation_params(), ids=_case_id)
async def test_observer_cannot_mutate(observer_client, case):
    """`OBSERVER` не мутирует: POST/PUT/PATCH/DELETE → 403.

    Наблюдатель — владелец проекта в фейке, поэтому 403 может прийти только
    от ролевого гейта. Любой другой статус означает, что запрос прошёл
    авторизацию и дошёл до обработчика. Кейсы из `OBSERVER_MUTATION_DEBT`
    помечены xfail(strict=True): пока долг не закрыт — xfail, после закрытия —
    XPASS и падение прогона (маркер нельзя забыть).
    """
    method, path = case
    status = await _call(observer_client, method, path)
    assert status == 403, (
        f"{method} {path}: наблюдатель не отвергнут ({status}) — запрос прошёл "
        "авторизацию. Ролевого ограничения на запись в API-слое нет: "
        "исключение `enforce_ownership` смотрит только на владельца проекта, "
        "а `User.role` не проверяется. После R3.1 (изоляция по членству) это "
        "станет дырой: членство `observer` должно быть только на чтение."
    )


async def _violations(client: httpx.AsyncClient) -> set[tuple[str, str]]:
    """Кейсы матрицы, где наблюдателя не отвергли (статус не 403)."""
    return {
        case
        for case in _cases(MUTATING_METHODS)
        if await _call(client, *case) != 403
    }


async def test_no_new_mutation_debt(observer_client):
    """Порог: новый маршрут, который наблюдатель проходит, — падение.

    Долг живёт в `OBSERVER_MUTATION_DEBT`, а не в xfail «на всё». Поэтому
    растущий список нельзя спрятать: новый кейс становится `failure`, а не
    ещё одним xfail.
    """
    measured = await _violations(observer_client)
    added = sorted(measured - OBSERVER_MUTATION_DEBT)
    assert not added, (
        f"долг R3.1 вырос: наблюдатель проходит авторизацию на {added}. "
        f"Кейсов долга {len(measured)}, baseline — {BASELINE_MUTATION_DEBT}. "
        "Добавьте ролевой гейт (require_admin_on_write/_require_gip) или "
        "осознанно расширьте реестр с обоснованием."
    )
    assert len(measured) <= BASELINE_MUTATION_DEBT, (
        f"кейсов долга {len(measured)} > baseline {BASELINE_MUTATION_DEBT}"
    )


async def test_mutation_debt_registry_is_actual(observer_client):
    """Реестр совпадает с замером: и рост, и починка требуют правки реестра."""
    measured = await _violations(observer_client)
    fixed = sorted(OBSERVER_MUTATION_DEBT - measured)
    assert not fixed, (
        f"долг R3.1 закрыт для {fixed} — уберите эти кейсы из "
        "OBSERVER_MUTATION_DEBT и уменьшите BASELINE_MUTATION_DEBT "
        f"(сейчас {BASELINE_MUTATION_DEBT})."
    )
    assert measured == OBSERVER_MUTATION_DEBT, (
        "реестр долга разошёлся с замером: "
        f"замерено {len(measured)} кейсов, в реестре "
        f"{len(OBSERVER_MUTATION_DEBT)}"
    )
    assert len(OBSERVER_MUTATION_DEBT) == BASELINE_MUTATION_DEBT == 0, (
        "долг R3.1 закрыт целиком (61 кейс замера 10.12.2026, закрыты "
        "итерациями 1–2): реестр и baseline должны быть пусты. Новый "
        "проходящий кейс — не повод поднимать baseline, а повод объявить "
        "ROLE_GUARD: "
        f"реестр {len(OBSERVER_MUTATION_DEBT)}, "
        f"baseline {BASELINE_MUTATION_DEBT}"
    )


@pytest.mark.parametrize("case", _read_cases(), ids=_case_id)
async def test_observer_can_read(observer_client, case):
    """`OBSERVER` читает: GET → не 403 (кроме чтения, закрытого по замыслу)."""
    method, path = case
    status = await _call(observer_client, method, path)
    if (method, path) in READ_DENIED_BY_DESIGN:
        assert status == 403, (
            f"{method} {path}: ожидался отказ по роли "
            f"({READ_DENIED_BY_DESIGN[(method, path)]}), получено {status}"
        )
        return
    assert status != 403, (
        f"{method} {path}: чтение наблюдателю запрещено ({status}). Если это "
        "осознанное ограничение — внесите маршрут в READ_DENIED_BY_DESIGN "
        "с причиной; иначе после R3.1 наблюдатель-участник потеряет чтение."
    )


def test_read_denied_allowlist_has_reasons():
    """Allowlist чтения без причины — не allowlist."""
    for key, reason in READ_DENIED_BY_DESIGN.items():
        method, path = key
        assert reason.strip(), f"{method} {path}: нужна причина"
        assert key in set(_cases(READ_METHODS)), (
            f"{method} {path}: маршрута под гвардом нет — пункт устарел"
        )


def test_read_only_post_cases_are_actual_and_have_reasons():
    """POST-чтение: причина обязательна, а маршрут — под гвардом и с гейтом.

    Пункт исключён из мутирующих кейсов, поэтому он же не должен теряться из
    виду: «не мутация» подтверждается объявленной операцией на эндпоинте, а
    не молчанием теста.
    """
    guarded = {(method, route.path) for _r, route in _guarded_routes() for method in route.methods}
    for key, reason in READ_ONLY_POST_CASES.items():
        method, path = key
        assert reason.strip(), f"{method} {path}: нужна причина"
        assert key in guarded, f"{method} {path}: маршрута под гвардом нет"
        route = next(
            route
            for _router, route in _guarded_routes()
            if route.path == path and method in route.methods
        )
        assert getattr(route.endpoint, "required_operation", None) is not None, (
            f"{method} {path}: операция не объявлена явно (explicit_operation) — "
            "гейт возьмёт её из HTTP-метода, и кейс станет мутацией"
        )
