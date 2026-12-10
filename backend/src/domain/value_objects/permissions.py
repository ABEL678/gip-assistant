"""Матрица прав «роль × операция» (шаг R3.1).

Единственный источник истины о правах: какая глобальная роль (`UserRole`)
допускается к какой операции над проектными данными и над глобальными
сущностями (справочники, настройки LLM, журналы без проекта). Слой API не
решает это сам: роутер объявляет, что его маршруты подлежат проверке
(`access.ROLE_GUARD`), а `PermissionService` сверяет роль пользователя с
этой матрицей.

Почему данные, а не `if` по обработчикам: матрицу видно целиком и её можно
проверить тестом (`backend/tests/test_permission_gate.py`). Роут, забывший
проверку, ловит сторожевой тест `test_guarded_routers_declare_gate`, а не
пользователь; новый HTTP-метод без операции в `OPERATION_BY_METHOD` гейт
отвергает (fail-closed), а не пропускает.

Область действия шага R3.1: матрица стоит **поверх** существующей изоляции
(`enforce_ownership`). Изоляция переезжает на членство в проекте, а флаг
`users.is_admin` — на роль `ADMIN` отдельными шагами (R3.2 / R2.x), матрица
эти шаги не заменяет и не опережает.
"""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from backend.src.domain.value_objects.enums import UserRole


class Operation(StrEnum):
    """Операция, на которую проверяется роль.

    `READ`/`CREATE`/`UPDATE`/`DELETE` — проектные данные. Три «глобальные»
    операции не привязаны к проекту: справочники ГОСТ, настройки LLM и
    журналы без проекта (журнал вызовов спайна, журнал агента без
    `project_id`). Они объявлены здесь, чтобы политика читалась одним
    файлом; их действующие гейты (`require_admin`, `require_admin_on_write`,
    `_require_gip_or_admin`) на этом шаге не переписаны — это R2.x.
    """

    READ = "read"
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    MANAGE_DICTIONARIES = "manage_dictionaries"
    MANAGE_LLM_SETTINGS = "manage_llm_settings"
    READ_GLOBAL_JOURNALS = "read_global_journals"


#: Операции записи: чтение разрешено всем ролям, запись — не всем.
PROJECT_WRITE_OPERATIONS = frozenset(
    {Operation.CREATE, Operation.UPDATE, Operation.DELETE}
)

#: HTTP-метод → операция. `None` из `operation_for_method` означает метод,
#: которого матрица не знает: гейт отвечает 403 (fail-closed).
OPERATION_BY_METHOD: Mapping[str, Operation] = MappingProxyType(
    {
        "GET": Operation.READ,
        "HEAD": Operation.READ,
        "OPTIONS": Operation.READ,
        "POST": Operation.CREATE,
        "PUT": Operation.UPDATE,
        "PATCH": Operation.UPDATE,
        "DELETE": Operation.DELETE,
    }
)

#: Матрица «роль × операции». `ADMIN` — полный доступ (в том числе
#: справочники, настройки LLM, журналы). `ORG_HEAD`, `GIP`, `GROUP_LEAD` —
#: полный доступ к проектным данным (границу проекта держит изоляция, а не
#: матрица). `OBSERVER` — только чтение: наблюдатель не мутирует.
ROLE_OPERATIONS: Mapping[UserRole, frozenset[Operation]] = MappingProxyType(
    {
        UserRole.ADMIN: frozenset(Operation),
        UserRole.ORG_HEAD: frozenset(
            {
                Operation.READ,
                Operation.CREATE,
                Operation.UPDATE,
                Operation.DELETE,
            }
        ),
        UserRole.GIP: frozenset(
            {
                Operation.READ,
                Operation.CREATE,
                Operation.UPDATE,
                Operation.DELETE,
                # как `_require_gip_or_admin` в `routes/spine.py`
                Operation.READ_GLOBAL_JOURNALS,
            }
        ),
        UserRole.GROUP_LEAD: frozenset(
            {
                Operation.READ,
                Operation.CREATE,
                Operation.UPDATE,
                Operation.DELETE,
            }
        ),
        UserRole.OBSERVER: frozenset({Operation.READ}),
    }
)


def operation_for_method(method: str) -> Operation | None:
    """Операция для HTTP-метода; `None` — метод матрице неизвестен."""
    return OPERATION_BY_METHOD.get(method.upper())
