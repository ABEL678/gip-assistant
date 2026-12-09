"""Сторожевой тест границы API: покрытие `enforce_ownership` (шаг 6.1, B1).

Корневая причина дефекта B1 приёмочного аудита: guard `enforce_ownership`
(fail-open) сопоставляет путь роута со списком известных path-параметров, и
новый ресурс (`rfi_id`) молча не проверялся. Здесь интроспекция роутеров
сверяет path-параметры всех маршрутов под `AUTH_GUARDED` с набором
`OWNERSHIP_PATH_PARAMS` из `access.py`, поэтому новый `{something_id}` без
ветки guard'а роняет тест, а не остаётся незамеченным.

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
# осознанно не нужна. Не пустой молчаливый список: на каждый пункт — причина.
UNGUARDED_PATH_PARAMS = {
    # ГОСТ-справочник типов документов глобальный (не принадлежит проекту):
    # чтение — любому аутентифицированному, запись — require_admin_on_write.
    "code": "глобальный справочник: поиск типа документа по коду",
    "document_type_id": "глобальный справочник: тип документа по ID",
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
            if name in OWNERSHIP_PATH_PARAMS or name in UNGUARDED_PATH_PARAMS:
                continue
            methods = "/".join(sorted(route.methods))
            uncovered.append(
                f"path-параметр {name} не покрыт enforce_ownership: "
                f"{methods} {route.path}"
            )
    assert not uncovered, "\n".join(sorted(uncovered))


def test_unguarded_allowlist_has_reasons():
    """Allowlist без обоснований — не allowlist."""
    for name, reason in UNGUARDED_PATH_PARAMS.items():
        assert reason.strip(), f"path-параметр {name}: нужна причина исключения"
    assert not set(UNGUARDED_PATH_PARAMS) & OWNERSHIP_PATH_PARAMS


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
