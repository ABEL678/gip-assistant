"""Ролевой гейт «роль × операция»: матрица, сервис и охват роутеров (R3.1).

Три уровня проверки:

1. **Матрица** (`domain/value_objects/permissions.py`) — данные: кто что
   может. Инварианты: `ADMIN` — полный доступ, проектные роли
   (`GIP`/`GROUP_LEAD`/`ORG_HEAD`) пишут проектные данные, `OBSERVER` —
   только читает, глобальные операции (справочники, настройки LLM, журналы)
   не достаются никому, кроме `ADMIN`/`GIP`.
2. **Гейт** (`adapters/api/access.py::require_permission`) — перевод решения
   матрицы в 403 и в порядок зависимостей; неизвестный HTTP-метод отвергается
   (fail-closed), а не пропускается.
3. **Охват** — сторожевой тест на интроспекции роутеров: каждый роутер под
   `AUTH_GUARDED` либо объявляет `ROLE_GUARD`, либо явно зарегистрирован в
   реестре долга с причиной. Так новый роутер, скопированный с
   `AUTH_GUARDED` без ролевой проверки, падает тестом, а не остаётся дырой.

Реестр долга — не «разрешение навсегда»: пункт обязан быть живым роутером
без гейта, а число пунктов зафиксировано, поэтому закрытие домена требует
правки реестра (как и снятие `xfail` в `test_role_access_matrix.py`).
"""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import (
    ROLE_GUARD,
    effective_role,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.domain.entities.user import User
from backend.src.domain.services.permission_service import (
    PermissionDeniedError,
    PermissionService,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.src.domain.value_objects.permissions import (
    OPERATION_BY_METHOD,
    PROJECT_WRITE_OPERATIONS,
    ROLE_OPERATIONS,
    Operation,
    operation_for_method,
)

#: Роутеры под `AUTH_GUARDED`, которым ролевой гейт ещё не объявлен.
#: Причина обязательна: молчаливый список неотличим от забытой проверки.
#: После итерации 2 шага R3.1 здесь остались **только** роутеры со своими
#: действующими гейтами; шаг R2.x перевёл эти гейты с легаси-флага
#: `users.is_admin` на роль (`require_admin_on_write`, `require_gip_or_admin`,
#: `require_operation(READ_GLOBAL_JOURNALS)`), но на `ROLE_GUARD` их пока не
#: перевёл — объявление матрицы на уровне роутера для них отдельный шаг.
ROUTERS_WITHOUT_ROLE_GUARD = {
    "document_types_router": (
        "глобальный справочник ГОСТ: запись уже закрыта "
        "require_admin_on_write на уровне роутера (роль `ADMIN`, с R2.x без "
        "флага); переезд на операцию MANAGE_DICTIONARIES — отдельный шаг"
    ),
    "release_stages_router": (
        "точечные гейты в обработчиках (require_gip_or_admin: ГИП или ADMIN); "
        "запись уже закрыта для наблюдателя, переезд на ROLE_GUARD — "
        "отдельный шаг"
    ),
    "spine_router": (
        "глобальные журналы/очереди спайна: доступ require_operation"
        "(READ_GLOBAL_JOURNALS) и require_gip_or_admin в обработчиках "
        "(списки READ_DENIED_BY_DESIGN в test_role_access_matrix)"
    ),
}

#: Число роутеров под `AUTH_GUARDED` и с гейтом — зафиксировано шагом R3.1.
#: Итерация 1 закрыла 10 роутеров, итерация 2 — ещё 10 (goals,
#: entity-types/entities, results, rfis, actions, projects, import, agents,
#: matrix, tasks); остаток — три роутера со своими гейтами (реестр выше).
#: Шаг R2.5 добавил 24-й роутер — `project_members` (состав проекта) — сразу с
#: `ROLE_GUARD` и собственной операцией `MEMBERS`, поэтому оба счётчика +1.
#: Ось времени (`timeline`, ветка `feat/timeline`) — 25-й роутер, сразу с
#: `ROLE_GUARD`: чтение графика идёт по матрице прав, поэтому оба счётчика +1.
#: Планирование исполнителей (`executor_plans`, ветка `feat/executors-planning`)
#: — 26-й роутер, сразу с `ROLE_GUARD`: чтение и решение по разделу идут по
#: матрице прав, а «свой раздел» дополнительно режет домен.
#: Пакет 2 методик (`root_causes`, ветка `feat/management-methods-p2`) — 27-й
#: роутер, сразу с `ROLE_GUARD`: дерево причин и корректирующие действия идут
#: по матрице прав. Разбор цикла — маршрут в `release_stages` (свой гейт).
GUARDED_ROUTERS_COUNT = 27
GATED_ROUTERS_COUNT = 24


def _iter_calls(dependant):
    """Все callables в дереве зависимостей маршрута (рекурсивно)."""
    for dep in dependant.dependencies:
        yield dep.call
        yield from _iter_calls(dep)


def _declares(dependency, router, route: APIRoute | None = None) -> bool:
    """Объявлена ли зависимость на роутере или маршруте (или в их дереве)."""
    declared = [*getattr(router, "dependencies", [])]
    if route is not None:
        declared.extend(route.dependencies)
        if any(call is dependency for call in _iter_calls(route.dependant)):
            return True
    return any(getattr(dep, "dependency", None) is dependency for dep in declared)


def _guarded_routers() -> list[tuple[str, object]]:
    """Роутеры, у которых есть маршрут под `AUTH_GUARDED`."""
    found = []
    for name in routes_ns.__all__:
        router = getattr(routes_ns, name)
        if any(
            isinstance(route, APIRoute) and _declares(enforce_ownership, router, route)
            for route in router.routes
        ):
            found.append((name, router))
    return found


def _gated_routers() -> list[tuple[str, object]]:
    """Роутеры, объявившие ролевой гейт `ROLE_GUARD`."""
    return [
        (name, router)
        for name, router in _guarded_routers()
        if _declares(require_permission, router)
    ]


# ---------- матрица ----------


def test_admin_has_every_operation():
    """`ADMIN` — полный доступ: и проектные данные, и глобальные вещи."""
    assert ROLE_OPERATIONS[UserRole.ADMIN] == frozenset(Operation)


@pytest.mark.parametrize(
    "role", [UserRole.GIP, UserRole.GROUP_LEAD, UserRole.ORG_HEAD]
)
def test_project_roles_write_project_data(role: UserRole):
    """Проектные роли не теряют запись: границу проекта держит изоляция."""
    assert PROJECT_WRITE_OPERATIONS <= ROLE_OPERATIONS[role]
    assert Operation.READ in ROLE_OPERATIONS[role]


def test_observer_reads_but_does_not_write():
    """Наблюдатель — чтение: ни одной операции записи."""
    observer = ROLE_OPERATIONS[UserRole.OBSERVER]
    assert observer == frozenset({Operation.READ})
    assert not observer & PROJECT_WRITE_OPERATIONS


@pytest.mark.parametrize("role", [UserRole.GIP, UserRole.GROUP_LEAD])
def test_project_roles_cannot_manage_global_things(role: UserRole):
    """Справочники и настройки LLM — только `ADMIN`, даже для ГИП."""
    assert Operation.MANAGE_DICTIONARIES not in ROLE_OPERATIONS[role]
    assert Operation.MANAGE_LLM_SETTINGS not in ROLE_OPERATIONS[role]


def test_global_journals_are_gip_and_admin_only():
    """Журналы без проекта — ГИП и `ADMIN` (как `_require_gip_or_admin`)."""
    allowed = {
        role
        for role in ROLE_OPERATIONS
        if Operation.READ_GLOBAL_JOURNALS in ROLE_OPERATIONS[role]
    }
    assert allowed == {UserRole.GIP, UserRole.ADMIN}


def test_members_operation_is_narrower_than_project_write():
    """Состав проекта (R2.5) уже проектной записи: `GROUP_LEAD` его не имеет.

    Матрица записи проектных данных осталась прежней (`GROUP_LEAD` пишет
    цели/задачи/документы), но управление составом — выдача ролей в проекте —
    дано только `ADMIN`, `GIP` и `ORG_HEAD`: выдача `gip` это повышение, и
    роль ниже `gip` её не получает (как и передачу владения в
    `ProjectService._ensure_can_change_owner`).
    """
    allowed = {
        role
        for role in ROLE_OPERATIONS
        if Operation.MEMBERS in ROLE_OPERATIONS[role]
    }
    assert allowed == {UserRole.ADMIN, UserRole.ORG_HEAD, UserRole.GIP}
    assert Operation.MEMBERS not in PROJECT_WRITE_OPERATIONS
    assert Operation.MEMBERS not in ROLE_OPERATIONS[UserRole.OBSERVER]


def test_matrix_has_no_unknown_roles():
    """Матрица покрывает все роли домена: непокрытая роль — молчаливый 403."""
    assert set(ROLE_OPERATIONS) == set(UserRole)


@pytest.mark.parametrize("method,operation", sorted(OPERATION_BY_METHOD.items()))
def test_operation_for_method(method: str, operation: Operation):
    """HTTP-метод → операция, включая регистронезависимость."""
    assert operation_for_method(method) is operation
    assert operation_for_method(method.lower()) is operation


def test_unknown_method_has_no_operation():
    """Неизвестный метод не получает операцию — гейт его отвергнет."""
    assert operation_for_method("TRACE") is None
    assert operation_for_method("CUSTOM") is None


def test_every_mutating_method_used_by_routers_has_operation():
    """Новый метод мутации без операции в матрице — падение, а не дыра."""
    used = {
        method
        for name, router in _guarded_routers()
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    missing = sorted(method for method in used if operation_for_method(method) is None)
    assert not missing, (
        f"методы {missing} не сопоставлены операции в OPERATION_BY_METHOD — "
        "гейт отвергнет их (fail-closed), но и матрица обязана их знать"
    )


# ---------- сервис ----------


def test_service_denies_and_reports_reason():
    """Отказ несёт роль и операцию — из них строится текст 403."""
    service = PermissionService()
    assert service.can(UserRole.OBSERVER, Operation.READ)
    with pytest.raises(PermissionDeniedError) as err:
        service.require(UserRole.OBSERVER, Operation.CREATE)
    assert err.value.role is UserRole.OBSERVER
    assert err.value.operation is Operation.CREATE


def test_service_accepts_custom_matrix():
    """Матрица подменяема: сервис не зашит на глобальные данные."""
    service = PermissionService(
        {UserRole.OBSERVER: frozenset({Operation.CREATE})}
    )
    assert service.can(UserRole.OBSERVER, Operation.CREATE)
    assert not service.can(UserRole.OBSERVER, Operation.READ)


# ---------- гейт ----------


def _request(method: str) -> SimpleNamespace:
    """Минимальный `Request` для гейта: он читает только метод."""
    return SimpleNamespace(method=method)


async def test_gate_denies_observer_on_write():
    """Наблюдатель на запись — 403 от гейта."""
    observer = User(name="Наблюдатель", role=UserRole.OBSERVER)
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(HTTPException) as err:
            await require_permission(_request(method), observer)
        assert err.value.status_code == 403


async def test_gate_allows_observer_to_read():
    """Чтение наблюдателю разрешено: гейт — не запрет на чтение."""
    observer = User(name="Наблюдатель", role=UserRole.OBSERVER)
    assert await require_permission(_request("GET"), observer) is None


async def test_gate_denies_unknown_method():
    """Неизвестный метод — 403 (fail-closed), а не пропуск."""
    observer = User(name="Наблюдатель", role=UserRole.OBSERVER)
    with pytest.raises(HTTPException) as err:
        await require_permission(_request("TRACE"), observer)
    assert err.value.status_code == 403


def test_admin_privilege_comes_from_role_not_flag():
    """R2.x: админ-права даёт роль `ADMIN`, легаси-флаг `is_admin` — нет.

    До R2.x `effective_role` приравнивал флаг к роли `ADMIN`, и пользователь
    с флагом без роли получал полный доступ матрицы. После вытеснения флага
    (все проверки переведены на роль) единственный источник привилегии —
    роль; тест стережёт возврат чтения флага в гейт.
    """
    flagged = User(name="Админ", role=UserRole.OBSERVER, is_admin=True)
    assert effective_role(flagged) is UserRole.OBSERVER
    assert not PermissionService().can(
        effective_role(flagged), Operation.MANAGE_DICTIONARIES
    )
    assert effective_role(User(name="Админ", role=UserRole.ADMIN)) is UserRole.ADMIN
    assert effective_role(User(name="ГИП", role=UserRole.GIP)) is UserRole.GIP


# ---------- регресс F1: роль из БД ----------


def _db_row(**overrides) -> UserModel:
    """Строка `users`, как её отдаёт драйвер: `role` — **строка**.

    Колонка `users.role` объявлена `Mapped[str]`/`String(20)` (проверка
    допустимых значений — CHECK в БД), поэтому из `select` приходит
    `"OBSERVER"`, а не `UserRole.OBSERVER`.
    """
    values = {
        "id": uuid4(),
        "name": "Наблюдатель",
        "role": "OBSERVER",
        "is_active": True,
        "is_admin": False,
    }
    values.update(overrides)
    return UserModel(**values)


def _repo_reading(model: UserModel) -> SqlAlchemyUserRepository:
    """Репозиторий поверх сессии, чей `execute` возвращает эту строку."""
    result = MagicMock()
    result.scalar_one_or_none.return_value = model
    session = AsyncMock()
    session.execute.return_value = result
    return SqlAlchemyUserRepository(session)


async def test_repository_returns_typed_role():
    """Граница адаптера отдаёт домену `UserRole`, а не строку из БД."""
    model = _db_row()
    user = await _repo_reading(model).get_by_id(model.id)
    assert user is not None
    assert user.role is UserRole.OBSERVER


async def test_repository_falls_back_to_observer_on_unknown_role(caplog):
    """Неизвестная роль в БД не роняет чтение: `OBSERVER` + предупреждение.

    `OBSERVER` — наименьшие права, поэтому порча строки даёт отказ в правах
    (fail-closed), а не 500 на всех запросах пользователя и не повышение.
    """
    model = _db_row(role="SUPERUSER")
    with caplog.at_level(logging.WARNING):
        user = await _repo_reading(model).get_by_id(model.id)
    assert user is not None
    assert user.role is UserRole.OBSERVER
    assert "SUPERUSER" in caplog.text


async def test_gate_denies_observer_read_from_database():
    """Регресс F1: отказ по роли из БД — 403, а не `AttributeError` → 500.

    Путь целиком прод-шный, домен не подменяется: строка БД →
    `SqlAlchemyUserRepository.get_by_id` (реальный `_to_domain`) →
    `require_permission` на мутирующем методе. До правки роль приходила
    строкой, и `PermissionDeniedError` падал на `role.value`; FastAPI
    отвечал 500 на всех отказах `ROLE_GUARD`.
    """
    model = _db_row()
    observer = await _repo_reading(model).get_by_id(model.id)
    assert observer is not None

    with pytest.raises(HTTPException) as err:
        await require_permission(_request("POST"), observer)

    assert err.value.status_code == 403
    assert "OBSERVER" in err.value.detail


def test_service_compares_role_string_against_matrix():
    """Сервис понимает роль-строку: сверка по матрице, а не падение."""
    service = PermissionService()
    assert service.can("OBSERVER", Operation.READ)
    assert not service.can("OBSERVER", Operation.CREATE)


def test_service_denies_unknown_role_string():
    """Неизвестная роль — отказ (fail-closed), не 500 и не пропуск."""
    service = PermissionService()
    assert not service.can("SUPERUSER", Operation.READ)
    with pytest.raises(PermissionDeniedError) as err:
        service.require("SUPERUSER", Operation.READ)
    assert "SUPERUSER" in str(err.value)


def test_role_guard_is_router_level_dependency():
    """`ROLE_GUARD` объявляется в `dependencies` роутера, как `AUTH_GUARDED`."""
    assert [dep.dependency for dep in ROLE_GUARD] == [require_permission]


# ---------- охват роутеров ----------


def test_guarded_routers_declare_gate():
    """Под `AUTH_GUARDED` — либо гейт, либо явно названный долг с причиной."""
    unaccounted = sorted(
        name
        for name, _router in _guarded_routers()
        if name not in ROUTERS_WITHOUT_ROLE_GUARD
        and not _declares(require_permission, _router)
    )
    assert not unaccounted, (
        f"роутеры {unaccounted} под AUTH_GUARDED без ролевого гейта: "
        "объявите ROLE_GUARD в dependencies или внесите роутер в "
        "ROUTERS_WITHOUT_ROLE_GUARD с причиной"
    )


def test_debt_registry_has_reasons():
    """Реестр без причины — забытая проверка, а не исключение."""
    for name, reason in ROUTERS_WITHOUT_ROLE_GUARD.items():
        assert reason.strip(), f"{name}: нужна причина"
        assert name in routes_ns.__all__, f"{name}: такого роутера нет"


def test_debt_registry_is_actual():
    """Пункт реестра обязан быть живым роутером под гвардом без гейта."""
    guarded = dict(_guarded_routers())
    problems = []
    for name in sorted(ROUTERS_WITHOUT_ROLE_GUARD):
        if name not in guarded:
            problems.append(f"{name}: роутера под AUTH_GUARDED нет — пункт устарел")
        elif _declares(require_permission, guarded[name]):
            problems.append(
                f"{name}: гейт уже объявлен — уберите пункт из "
                "ROUTERS_WITHOUT_ROLE_GUARD и уменьшите счётчики"
            )
    assert not problems, "\n".join(problems)


def test_routers_counts_are_pinned():
    """Число роутеров зафиксировано: новый роутер требует решения о гейте."""
    guarded = _guarded_routers()
    gated = _gated_routers()
    assert len(guarded) == GUARDED_ROUTERS_COUNT, (
        f"под AUTH_GUARDED {len(guarded)} роутеров, ожидалось "
        f"{GUARDED_ROUTERS_COUNT}: решите, нужен ли новому роутеру ROLE_GUARD"
    )
    assert len(gated) == GATED_ROUTERS_COUNT, (
        f"с ролевым гейтом {len(gated)} роутеров, ожидалось "
        f"{GATED_ROUTERS_COUNT}: обновите GATED_ROUTERS_COUNT и реестр долга"
    )
    assert len(guarded) - len(gated) == len(ROUTERS_WITHOUT_ROLE_GUARD)


@pytest.mark.parametrize(
    "name",
    [
        # итерация 1: документы, решения, помещения
        "documents_router",
        "document_versions_router",
        "document_links_router",
        "revisions_router",
        "decisions_router",
        "norms_router",
        "decision_norms_router",
        "decision_links_router",
        "premises_router",
        "project_standards_router",
        # итерация 2: цели, сущности, результаты, RFI, действия, проекты,
        # импорт, агенты, матрица, задачи
        "goals_router",
        "entity_types_router",
        "results_router",
        "rfis_router",
        "actions_router",
        "projects_router",
        "import_excel_router",
        "agents_router",
        "matrix_router",
        "tasks_router",
        # шаг R2.5: состав проекта — своя операция MEMBERS, гейт на роутере
        "project_members_router",
        # планирование исполнителей: гейт на роутере, «свой раздел» — домен
        "executor_plans_router",
    ],
)
def test_domains_closed_by_r31(name: str):
    """Домены, закрытые шагом R3.1, объявляют гейт (регресс на откат)."""
    router = getattr(routes_ns, name)
    assert _declares(require_permission, router), name
