"""Доменная сущность EmailVerificationToken (задача 6.1a)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4


@dataclass(frozen=True)
class EmailVerificationToken:
    """Выданный токен подтверждения email.

    Наружу (в письмо) уходит исходное значение; здесь — только его SHA-256
    хеш: домен не оперирует секретом, который можно предъявить.
    """

    user_id: UUID
    token_hash: str
    expires_at: datetime
    used_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)

    def is_expired(self, now: datetime | None = None) -> bool:
        """Срок действия истёк (или равен `now`)."""
        return self.expires_at <= (now or datetime.now(UTC))

    def is_used(self) -> bool:
        """Токен уже погашен (одноразовость)."""
        return self.used_at is not None
