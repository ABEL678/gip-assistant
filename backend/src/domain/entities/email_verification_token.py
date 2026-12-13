"""Доменная сущность EmailVerificationToken (задача 6.1a, вход по коду).

С 16.12.2026 в письме уходит не ссылка с токеном, а короткий код (6 цифр,
решение владельца «вход по коду»): код вводится на странице фронта и уходит
телом POST, поэтому не оседает ни в логах прокси, ни в истории браузера.
Токен как сущность остался: он же — запись о выдаче (срок, одноразовость,
счётчик неудачных вводов).

Наружу (в письмо) уходит исходный код; здесь — только его HMAC-SHA256:
домен не оперирует секретом, который можно предъявить.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4


@dataclass(frozen=True)
class EmailVerificationToken:
    """Выданный код подтверждения email.

    `token_hash` — HMAC от кода (см. `email_verification_service.hash_code`),
    `attempts` — сколько раз код ввели неверно (лимит защищает от перебора
    6 цифр).
    """

    user_id: UUID
    token_hash: str
    expires_at: datetime
    used_at: datetime | None = None
    attempts: int = 0
    id: UUID = field(default_factory=uuid4)

    def is_expired(self, now: datetime | None = None) -> bool:
        """Срок действия истёк (или равен `now`)."""
        return self.expires_at <= (now or datetime.now(UTC))

    def is_used(self) -> bool:
        """Код уже погашен (одноразовость)."""
        return self.used_at is not None

    def is_blocked(self, max_attempts: int) -> bool:
        """Исчерпан лимит попыток ввода (код больше не принимается)."""
        return self.attempts >= max_attempts
