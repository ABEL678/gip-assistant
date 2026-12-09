"""Доменная сущность User."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import UserRole


@dataclass
class User:
    """Пользователь."""

    name: str
    role: UserRole = UserRole.DESIGNER
    email: str | None = None
    telegram_id: int | None = None
    is_active: bool = True
    is_admin: bool = False
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    # Argon2-хеш пароля. None — вход по паролю недоступен (telegram-пользователь).
    password_hash: str | None = None
