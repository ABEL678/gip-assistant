"""Доменная сущность User."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import UserRole


@dataclass
class User:
    """Пользователь."""

    name: str
    role: UserRole = UserRole.OBSERVER
    email: str | None = None
    telegram_id: int | None = None
    is_active: bool = True
    is_admin: bool = False
    # Организация сотрудника (пакет R1.2). None — организация не задана.
    organization_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    # Argon2-хеш пароля. None — вход по паролю недоступен (telegram-пользователь).
    password_hash: str | None = None
    # Момент подтверждения email (задача 6.1a). None — адрес не подтверждён
    # (в т.ч. у всех учёток, созданных до появления подтверждения).
    email_verified_at: datetime | None = None

    @property
    def email_verified(self) -> bool:
        """Адрес подтверждён (производное от `email_verified_at`).

        Отдельного булева флага нет намеренно: два источника истины
        разошлись бы после первой же ручной правки.
        """
        return self.email_verified_at is not None

    def is_administrator(self) -> bool:
        """Админ-привилегия — только роль `ADMIN` (шаг R2.x).

        Поле `is_admin` — легаси-носитель эпохи до ролевой модели: после
        перевода всех проверок на роль оно не читается ни одной проверкой прав
        (осталось в модели/БД и в ответах API как совместимость контракта).
        Поэтому единственный источник ответа здесь — `role`: флаг, выставленный
        без роли, прав не даёт.
        """
        return self.role == UserRole.ADMIN
