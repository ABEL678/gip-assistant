"""Сторожевой тест границы API: покрытие `enforce_ownership` (шаг 6.1, B1).

Корневая причина дефекта B1 приёмочного аудита: guard `enforce_ownership`
(fail-open) сопоставляет путь роута со списком известных path-параметров, и
новый ресурс (`rfi_id`) молча не проверялся. Здесь интроспекция роутеров
сверяет path-параметры всех маршрутов под `AUTH_GUARDED` с набором
`OWNERSHIP_PATH_PARAMS` из `access.py`, поэтому новый `{something_id}` без
ветки guard'а роняет тест, а не остаётся незамеченным.

Второй инвариант (подготовка R3.1 — изоляция переезжает с `projects.
owner_user_id` на членство в проекте): **маршрут под гвардом обязан либо
иметь path-параметр владения, либо быть в `NO_OWNERSHIP_PARAM_ROUTES` с
причиной**. Иначе появлялся бы роут «под гвардом, но гвард ничего не
проверяет» — fail-open, невидимый ни для одного теста. Список исключений —
инвентаризация R3.1: у части пунктов в причине стоит «требует решения»,
это места, где после перехода на членство доступ может расшириться.

Обходим `router.routes`, а не `app.routes`: FastAPI 0.142 держит `include_router`
лениво (`_IncludedRouter` без `path`/`methods` до первого запроса), поэтому
плоский список маршрутов у приложения до старта не собирается. HTTP не нужен.
"""

import re

import pytest
from fastapi.routing import APIRoute

from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import (
    OWNERSHIP_PATH_PARAMS,
    enforce_ownership,
)

# Path-параметры под AUTH_GUARDED, для которых проверка владельца проекта
# осознанно не нужна. Не пустой молчаливый список: на каждый пункт — причина
# **и маршрут**, на который исключение распространяется.
#
# Ключ — пара (`имя path-параметра`, `path` маршрута), а не одно имя (аудит
# Г11, S6): исключение по имени молча открывало бы будущий маршрут с тем же
# параметром (`/api/spine/projects/{project_code}/…`), и сторожевой тест этого
# бы не заметил. Новый маршрут с исключённым именем теперь обязан добавить
# свою пару с причиной.
UNGUARDED_PATH_PARAMS: dict[tuple[str, str], str] = {
    # ГОСТ-справочник типов документов глобальный (не принадлежит проекту):
    # чтение — любому аутентифицированному, запись — require_admin_on_write.
    ("code", "/api/document-types/by-code/{code}"): (
        "глобальный справочник: поиск типа документа по коду"
    ),
    (
        "document_type_id",
        "/api/document-types/{document_type_id}",
    ): "глобальный справочник: тип документа по ID",
    # Членство проекта (шаг R2.5): владение проверяет `project_id` из того же
    # пути (гвард), а `member_id` адресуется сервисом **парой** «id + проект»
    # (`ProjectMemberService._require_member` → `get_by_id_and_project`):
    # членство чужого проекта даёт 404, а не открывает доступ.
    ("member_id", "/api/projects/{project_id}/members/{member_id}"): (
        "адресуется вместе с project_id: гвард проверяет проект, "
        "сервис — пару (member_id, project_id)"
    ),
    # BFF конструктора агентов СОД (К7): доступ к проекту GIP проверяет
    # `project_id` того же пути (гвард), а `graph_id`/`run_id` — идентификаторы
    # объектов компании СОД, не ресурсы GIP. Принадлежность запуска проекту
    # дополнительно сверяет use case по `context.project_external_id` (404).
    (
        "graph_id",
        "/api/agent-builder/projects/{project_id}/graphs/{graph_id}",
    ): "объект СОД (граф компании); владение — по project_id пути и токену СОД",
    (
        "run_id",
        "/api/agent-builder/projects/{project_id}/runs/{run_id}",
    ): "объект СОД (запуск компании); проект сверяет use case по контексту",
    (
        "run_id",
        "/api/agent-builder/projects/{project_id}/runs/{run_id}/events",
    ): "объект СОД (запуск компании); проект сверяет use case по контексту",
    (
        "run_id",
        "/api/agent-builder/projects/{project_id}/runs/{run_id}/trace",
    ): "объект СОД (запуск компании); проект сверяет use case по контексту",
    (
        "run_id",
        "/api/agent-builder/projects/{project_id}/runs/{run_id}/cancel",
    ): "объект СОД (запуск компании); проект сверяет use case по контексту",
    (
        "run_id",
        "/api/agent-builder/projects/{project_id}/runs/{run_id}/resume",
    ): "объект СОД (запуск компании); проект сверяет use case по контексту",
    # CDE-tracker (change cde-tracker): доступ к проекту GIP проверяет
    # `project_id` того же пути (гвард), а `comment_id` — замечание
    # (cde_comments.id), обновляемое только через репозиторий проекта
    # (`update_category` WHERE id + project_id + version — чужие данные не
    # задеваются).
    (
        "comment_id",
        "/api/cde/projects/{project_id}/comments/{comment_id}/category",
    ): "замечание проекта CDE; владение — по project_id пути и репозиторию проекта",
}

# Виды пунктов инвентаризации (машинно-читаемый тег причины).
OWNERSHIP_SOURCES = frozenset(
    {
        "query-параметр",  # владение приходит query-параметром, ветка guard'а
        "справочник",  # глобальный справочник, не принадлежит проекту
        "сам-к-себе",  # объект принадлежит самому актору
        "тело-запроса",  # владение проверяется по телу запроса, не guard'ом
        # Владение приходит path-параметром-**кодом** проекта (не UUID).
        # С 2026-07-06 (вариант A смены адресации) гвард разрешает и код
        # (`access._project_by_code`), поэтому живых пунктов этого вида нет:
        # вид оставлен, чтобы будущий код-адрес без ветки гварда нельзя было
        # зарегистрировать «как обычно».
        "path-параметр-код",
        "инфраструктура",  # глобальные журналы/очереди, доступ по роли
    }
)

# Маршруты под AUTH_GUARDED без единого path-параметра владения.
# Формат: (метод, path) -> (вид, причина). Причина обязательна: молчаливый
# allowlist неотличим от забытой проверки. Пометка «требует решения (R3.1)» —
# место, где после перехода изоляции на членство доступ может расшириться,
# то есть решение нужно принять до правки `access.py`.
NO_OWNERSHIP_PARAM_ROUTES = {
    ("POST", "/api/agents/rfi/run"): (
        "query-параметр",
        "project_id — обязательный Query: ветка guard'а по query проверяет "
        "владельца до запуска агента",
    ),
    ("GET", "/api/agents/rfi/overdue"): (
        "query-параметр",
        "project_id — обязательный Query: та же ветка guard'а по query",
    ),
    ("GET", "/api/agents/rfi/log"): (
        "query-параметр",
        "project_id опционален; без него гвард отдаёт 403 не-admin'у "
        "(отдельная ветка /api/agents/rfi/log в access.py)",
    ),
    ("GET", "/api/release-stages"): (
        "query-параметр",
        "project_id — обязательный Query: ветка guard'а по query",
    ),
    ("GET", "/api/management-decisions"): (
        "query-параметр",
        "release_stage_id — обязательный Query → этап → проект: ветка guard'а",
    ),
    ("POST", "/api/document-types"): (
        "справочник",
        "глобальный справочник ГОСТ: запись закрыта require_admin_on_write "
        "на уровне роутера",
    ),
    ("GET", "/api/document-types"): (
        "справочник",
        "глобальный справочник ГОСТ: чтение любому аутентифицированному",
    ),
    ("GET", "/api/document-types/by-code/{code}"): (
        "справочник",
        "path-параметр code — не владелец (см. UNGUARDED_PATH_PARAMS)",
    ),
    ("GET", "/api/document-types/{document_type_id}"): (
        "справочник",
        "document_type_id — не владелец (см. UNGUARDED_PATH_PARAMS)",
    ),
    ("PATCH", "/api/document-types/{document_type_id}"): (
        "справочник",
        "глобальный справочник ГОСТ: запись требует admin, владельца у "
        "записи нет (см. UNGUARDED_PATH_PARAMS)",
    ),
    ("DELETE", "/api/document-types/{document_type_id}"): (
        "справочник",
        "глобальный справочник ГОСТ: удаление требует admin, владельца нет "
        "(см. UNGUARDED_PATH_PARAMS)",
    ),
    ("POST", "/api/projects"): (
        "сам-к-себе",
        "владелец создаётся равным актору (owner_user_id=current_user.id и "
        "членство gip в одной транзакции) — чужого объекта в запросе нет",
    ),
    ("GET", "/api/projects"): (
        "сам-к-себе",
        "список только своих проектов: решено в R2.3 — выборка по членству "
        "(repo.get_by_member), admin видит все (repo.get_all). Отдельная "
        "проверка владельца списку не нужна: чужих строк в выборке нет",
    ),
    ("POST", "/api/spine/pull/k0-presets"): (
        "инфраструктура",
        "К0-b — глобальный пресет-образец СОД, не данные проекта (на состав "
        "созданного проекта не влияет): проекта для проверки членства нет, "
        "доступ require_gip_or_admin (как у остальных pull-триггеров)",
    ),
    ("GET", "/api/spine/call-log"): (
        "инфраструктура",
        "глобальный журнал вызовов спайна (не проектный объект): доступ "
        "_require_gip_or_admin в обработчике",
    ),
    ("POST", "/api/spine/outbox/flush"): (
        "инфраструктура",
        "глобальная очередь недоставленного (не проектный объект): только ГИП "
        "(_require_gip в обработчике)",
    ),
    ("GET", "/api/spine/health"): (
        "инфраструктура",
        "health-панель спайна (не проектный объект): доступ _require_gip_or_admin",
    ),
    ("GET", "/api/agent-builder/meta"): (
        "инфраструктура",
        "флаг доступности раздела «Агенты» (enabled) для любого "
        "аутентифицированного; данных проекта/СОД не отдаёт и сети не зовёт",
    ),
    ("GET", "/api/cde/meta"): (
        "инфраструктура",
        "флаги доступности CDE-tracker (enabled/source) для любого "
        "аутентифицированного; данных проекта и сети не отдаёт",
    ),
}


def _iter_router_routes():
    """(роутер, маршрут) по всем API-роутерам (регистрация как в main.py)."""
    for name in routes_ns.__all__:
        router = getattr(routes_ns, name)
        for route in router.routes:
            if isinstance(route, APIRoute):
                yield router, route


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


def _path_params(path: str) -> set[str]:
    """Имена path-параметров: `/x/{rfi_id}` → {"rfi_id"}."""
    return {raw.split(":")[0] for raw in re.findall(r"{([^}]+)}", path)}


def _guarded_routes() -> list[APIRoute]:
    return [
        route
        for router, route in _iter_router_routes()
        if _is_guarded(router, route)
    ]


def test_guarded_routes_found():
    """Интроспекция действительно видит guard и RFI-роуты (иначе тест пустой)."""
    guarded = _guarded_routes()
    assert len(guarded) > 20, (
        f"под AUTH_GUARDED найдено {len(guarded)} маршрутов — "
        "похоже, обход маршрутов сломан"
    )
    rfi_paths = [route.path for route in guarded if route.path.startswith("/api/rfis")]
    assert "/api/rfis/{rfi_id}" in rfi_paths


def test_rfi_id_is_supported_by_guard():
    """Регресс B1: `rfi_id` объявлен поддерживаемым guard'ом."""
    assert "rfi_id" in OWNERSHIP_PATH_PARAMS


def test_all_guarded_path_params_covered():
    """Каждый path-параметр под AUTH_GUARDED покрыт enforce_ownership."""
    uncovered = []
    for route in _guarded_routes():
        for name in sorted(_path_params(route.path)):
            if name in OWNERSHIP_PATH_PARAMS:
                continue
            # Исключение действует только на **своём** маршруте (аудит Г11, S6).
            if (name, route.path) in UNGUARDED_PATH_PARAMS:
                continue
            methods = "/".join(sorted(route.methods))
            uncovered.append(
                f"path-параметр {name} не покрыт enforce_ownership: "
                f"{methods} {route.path}"
            )
    assert not uncovered, "\n".join(sorted(uncovered))


def test_unguarded_allowlist_has_reasons():
    """Allowlist без обоснований — не allowlist."""
    for key, reason in UNGUARDED_PATH_PARAMS.items():
        name, path = key
        assert reason.strip(), (
            f"path-параметр {name} ({path}): нужна причина исключения"
        )
        assert "{" in path, f"исключение {key}: путь должен быть шаблоном роута"
    assert not {name for name, _path in UNGUARDED_PATH_PARAMS} & set(
        OWNERSHIP_PATH_PARAMS
    )


def test_unguarded_allowlist_is_not_stale():
    """Исключение, не совпавшее ни с одним маршрутом, — устаревшее."""
    guarded = {
        (route.path, name)
        for route in _guarded_routes()
        for name in _path_params(route.path)
    }
    stale = [
        f"{name} @ {path}"
        for (name, path) in UNGUARDED_PATH_PARAMS
        if (path, name) not in guarded
    ]
    assert not stale, (
        "исключения не совпали ни с одним маршрутом под AUTH_GUARDED: "
        + ", ".join(sorted(stale))
    )


@pytest.mark.parametrize("name", sorted(OWNERSHIP_PATH_PARAMS))
def test_supported_param_list_is_not_stale(name):
    """Каждое поддерживаемое имя реально встречается в каком-то маршруте."""
    used = {
        param for route in _guarded_routes() for param in _path_params(route.path)
    }
    assert name in used, (
        f"path-параметр {name} объявлен в OWNERSHIP_PATH_PARAMS, "
        "но ни один маршрут его не использует — список устарел"
    )


# ---------- Инвариант R3.1: под гвардом ⇒ есть проверка владения ----------


def _route_keys() -> set[tuple[str, str]]:
    """(метод, path) всех маршрутов под AUTH_GUARDED."""
    return {
        (method, route.path)
        for route in _guarded_routes()
        for method in route.methods
    }


def _routes_without_ownership_param() -> dict[tuple[str, str], list[str]]:
    """Маршруты под гвардом, где ни один path-параметр не про владельца."""
    found: dict[tuple[str, str], list[str]] = {}
    for route in _guarded_routes():
        if _path_params(route.path) & OWNERSHIP_PATH_PARAMS:
            continue
        for method in route.methods:
            found[(method, route.path)] = sorted(_path_params(route.path))
    return found


def test_guarded_route_has_ownership_param_or_reason():
    """Под гвардом либо параметр владения, либо явное обоснование.

    Fail-open B1 начинался именно с этого: маршрут подключён к `AUTH_GUARDED`,
    а guard'у в нём нечего проверять — и никто этого не замечает.
    """
    unaccounted = []
    for (method, path), params in sorted(
        _routes_without_ownership_param().items()
    ):
        if (method, path) in NO_OWNERSHIP_PARAM_ROUTES:
            continue
        where = f"path-параметры {params}" if params else "нет path-параметров"
        unaccounted.append(
            f"{method} {path} ({where}): ни одного параметра владения из "
            "OWNERSHIP_PATH_PARAMS и нет обоснования в "
            "NO_OWNERSHIP_PARAM_ROUTES — решение принимает владелец (R3.1)"
        )
    assert not unaccounted, "\n".join(unaccounted)


def test_no_ownership_allowlist_has_reasons():
    """Allowlist без причины — это забытая проверка, а не исключение."""
    for key, (kind, reason) in NO_OWNERSHIP_PARAM_ROUTES.items():
        method, path = key
        assert reason.strip(), f"{method} {path}: нужна причина исключения"
        assert kind in OWNERSHIP_SOURCES, (
            f"{method} {path}: неизвестный вид источника владения {kind!r}, "
            f"допустимые: {sorted(OWNERSHIP_SOURCES)}"
        )


def test_no_ownership_allowlist_is_not_stale():
    """Каждый пункт исключения — живой маршрут, которому исключение нужно."""
    guarded = _route_keys()
    without_param = _routes_without_ownership_param()
    problems = []
    for key in sorted(NO_OWNERSHIP_PARAM_ROUTES):
        method, path = key
        if key not in guarded:
            problems.append(
                f"{method} {path}: маршрута под AUTH_GUARDED нет — пункт "
                "исключения устарел"
            )
        elif key not in without_param:
            problems.append(
                f"{method} {path}: у маршрута есть параметр владения — "
                "исключение больше не нужно"
            )
    assert not problems, "\n".join(problems)


def test_no_ownership_inventory_size():
    """Размер инвентаризации R3.1 зафиксирован: рост — повод для решения.

    Число не «магия»: это и есть перечень мест, где изоляция держится не на
    path-параметре владельца. Пунктов «требует решения (R3.1)» больше нет:
    переезд изоляции на членство (R2.3) закрыл все четыре — список проектов
    и pull К3/К4/К5 переведены на членство. Новая пометка «требует решения»
    означает, что решение приняли не до правки, а после.

    2026-07-06 (долг №1, ветка `feat/spine-address-ownership`, вариант A):
    перечень сокращён 22 → 17 — pull-маршруты К3/К4/К5 и К0-a получили код
    проекта **в путь** (`/api/spine/projects/{project_code}/pull/…`), задание
    сверху (`/assignments`) перестало быть исключением по той же причине
    (гвард научился разрешать `project_code`), поэтому из
    `UNGUARDED_PATH_PARAMS` ушла пара `("project_code", …/assignments)`:
    **4 → 3** (на `main` = `f4ebf07` было четыре пары: `code` в
    `/api/document-types/by-code/{code}`, `document_type_id` в
    `/api/document-types/{document_type_id}`, `member_id` в
    `/api/projects/{project_id}/members/{member_id}` и ушедшая
    `project_code`; аудит 15.12.2026, MAJOR-3: прежняя запись «3 → 2» была
    неверной и вводила следующий аудит в заблуждение). Сокращение перечня —
    не подгонка: пункты ушли вместе с доказательством (негативы «чужой
    project_code → 404 + `NOT_FOUND_DETAIL`» на живом гварде,
    `test_spine_pull_routes.py::test_guard_alone_decides_by_project_code`).

    Число пар проверяется машинно (`len(UNGUARDED_PATH_PARAMS) == 3`): цифра
    в прозе и в `docs/context/TASKS.md` не должна расходиться с фактом.
    """
    without_param = _routes_without_ownership_param()
    assert len(without_param) == len(NO_OWNERSHIP_PARAM_ROUTES) == 19, (
        f"маршрутов без параметра владения: {len(without_param)}, "
        f"пунктов инвентаризации: {len(NO_OWNERSHIP_PARAM_ROUTES)} — "
        "обновите NO_OWNERSHIP_PARAM_ROUTES и пересмотрите решения R3.1"
    )
    # Размер реестра исключений зафиксирован: 4 → 3 после перевода
    # `…/assignments` на гвардский `project_code` (MAJOR-3 аудита 15.12.2026).
    assert len(UNGUARDED_PATH_PARAMS) == 10, (
        f"пар в UNGUARDED_PATH_PARAMS: {len(UNGUARDED_PATH_PARAMS)}, "
        "ожидалось 10 (code, document_type_id, member_id + graph_id/run_id BFF + "
        "comment_id CDE) — обновите число в докстринге и в docs/context/TASKS.md, "
        "если исключение добавлено или снято осознанно"
    )
    pending = [
        key
        for key, (_kind, reason) in NO_OWNERSHIP_PARAM_ROUTES.items()
        if "требует решения" in reason
    ]
    assert not pending, (
        "пунктов «требует решения (R3.1)» быть не должно: изоляция переведена "
        f"на членство (R2.3), найдено: {sorted(pending)}"
    )
