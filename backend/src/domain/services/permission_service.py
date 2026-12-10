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


class PermissionDeniedError(Exception):
    """Роль не допущена к операции по матрице прав."""

    def __init__(self, role: UserRole, operation: Operation) -> None:
        self.role = role
        self.operation = operation
        super().__init__(
            f"роль {role.value} не может выполнять операцию "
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

    def can(self, role: UserRole, operation: Operation) -> bool:
        """Допускается ли роль к операции."""
        return operation in self._matrix.get(role, frozenset())

    def require(self, role: UserRole, operation: Operation) -> None:
        """Проверить право; отказ — `PermissionDeniedError`."""
        if not self.can(role, operation):
            raise PermissionDeniedError(role, operation)
