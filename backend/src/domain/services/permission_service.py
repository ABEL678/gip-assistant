"""Сервис проверки прав «роль × операция» (шаг R3.1).

Домен отвечает на вопрос «можно ли этой роли эту операцию», но не знает ни
про HTTP, ни про 403: отказ — доменное исключение `PermissionDeniedError`,
а перевод в статус ответа делает адаптер
(`backend/src/adapters/api/access.py::require_permission`).
"""

from collections.abc import Mapping

from backend.src.domain.value_objects.enums import UserRole
from backend.src.domain.value_objects.permissions import (
    ROLE_OPERATIONS,
    Operation,
)


def _as_role(role: object) -> UserRole | None:
    """Роль для матрицы: enum или его строковое значение; иначе `None`.

    Строка проверяется по `UserRole`, поэтому мусор (`"SUPERUSER"`, `None`,
    произвольный объект) не «принимается по типу», а отвергается: `None`
    означает «роли нет» и даёт отказ (fail-closed).
    """
    if isinstance(role, UserRole):
        return role
    if isinstance(role, str):
        try:
            return UserRole(role)
        except ValueError:
            return None
    return None


class PermissionDeniedError(Exception):
    """Роль не допущена к операции по матрице прав."""

    def __init__(
        self, role: UserRole | str | None, operation: Operation
    ) -> None:
        self.role = role
        self.operation = operation
        # `.value` есть только у enum: роль может прийти строкой (адаптер,
        # будущий источник), и тогда текст ошибки не должен падать — иначе
        # отказ превращается в 500 вместо 403 (аудит R3.1, F1 и F10).
        role_text = getattr(role, "value", role)
        super().__init__(
            f"роль {role_text} не может выполнять операцию "
            f"{operation.value}"
        )


class PermissionService:
    """Сверка роли с матрицей `ROLE_OPERATIONS`.

    Матрица — данные (`domain/value_objects/permissions.py`); сервис только
    читает её. Подмена матрицы конструктором нужна тестам и будущим
    настройкам окружения, но по умолчанию используется единственная матрица.
    """

    def __init__(
        self,
        matrix: Mapping[UserRole, frozenset[Operation]] | None = None,
    ) -> None:
        self._matrix = ROLE_OPERATIONS if matrix is None else matrix

    def can(self, role: UserRole | str | None, operation: Operation) -> bool:
        """Допускается ли роль к операции.

        Роль нормализуется (`_as_role`): адаптер уже обязан отдавать enum
        (`adapters/db/repositories/user_repo.py`), но сервис не полагается на
        это — иначе рассинхрон типов снова стал бы 500 в отказе. Неизвестная
        роль — `False`, т. е. отказ, а не исключение.
        """
        normalized = _as_role(role)
        if normalized is None:
            return False
        return operation in self._matrix.get(normalized, frozenset())

    def require(self, role: UserRole | str | None, operation: Operation) -> None:
        """Проверить право; отказ — `PermissionDeniedError`."""
        if not self.can(role, operation):
            raise PermissionDeniedError(role, operation)
