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
(`enforce_ownership`). Изоляция переезжает на членство в проекте отдельным
шагом (R2.3); легаси-флаг `users.is_admin` вытеснен ролью `ADMIN` шагом R2.x —
проверки прав его не читают.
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
    `project_id`). Их гейты читают эту же матрицу: `READ_GLOBAL_JOURNALS` —
    `require_operation` в `adapters/api/access.py` (журнал агента без проекта,
    `/api/spine/call-log`, `/api/spine/health`).
    """

    READ = "read"
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    #: Состав проекта и роли участников (`project_members`) — отдельная
    #: операция, а не `CREATE`/`UPDATE`/`DELETE`: управление командой проекта
    #: ужесточено относительно правки его данных (`routes/project_members.py`,
    #: шаг R2.5). Отдельный код позволяет сузить круг ролей точечно: матрица
    #: записи проектных данных (`PROJECT_WRITE_OPERATIONS`) остаётся прежней, а
    #: составом управляют `ADMIN`, `GIP` и `ORG_HEAD` своей организации.
    MEMBERS = "members"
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
#:
#: Исключение из «полного доступа» — `Operation.MEMBERS` (шаг R2.5):
#: управление составом проекта дано `ADMIN`, `GIP` и `ORG_HEAD` своей
#: организации, но **не** `GROUP_LEAD`. Так же ужесточена передача владения
#: (`domain/services/project_service.py::_ensure_can_change_owner`): выдача
#: роли в проекте — повышение в правах, которое роль ниже `gip` не получает.
#: Область «своя организация» доводится до конца доменным правилом сервиса
#: (`ProjectMemberService._ensure_can_manage`), а не этой матрицей: у матрицы
#: нет объекта, по которому можно сравнить организации.
ROLE_OPERATIONS: Mapping[UserRole, frozenset[Operation]] = MappingProxyType(
    {
        UserRole.ADMIN: frozenset(Operation),
        UserRole.ORG_HEAD: frozenset(
            {
                Operation.READ,
                Operation.CREATE,
                Operation.UPDATE,
                Operation.DELETE,
                Operation.MEMBERS,
            }
        ),
        UserRole.GIP: frozenset(
            {
                Operation.READ,
                Operation.CREATE,
                Operation.UPDATE,
                Operation.DELETE,
                Operation.MEMBERS,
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
