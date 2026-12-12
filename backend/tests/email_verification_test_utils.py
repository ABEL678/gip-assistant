"""Дублёры для тестов email-подтверждения (задача 6.1a).

Образец — `auth_test_utils.py` / `spine_test_utils.py`: сеть и БД не
используются, адаптер почты подменяется записывающим дублёром, репозиторий
токенов — in-memory.
"""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from backend.src.domain.entities.email_verification_token import (
    EmailVerificationToken,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailDeliveryError, EmailPort
from backend.src.domain.ports.repositories import EmailVerificationRepository


class FakeEmailSender(EmailPort):
    """Порт почты без сети: пишет письма в список."""

    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = fail

    async def send(self, to: str, subject: str, text: str) -> None:
        if self.fail:
            raise EmailDeliveryError("SMTP не настроен: SMTP_HOST пуст")
        self.sent.append((to, subject, text))

    def last_text(self) -> str:
        """Тело последнего письма (None-безопасно для тестов)."""
        return self.sent[-1][2] if self.sent else ""

    def last_token(self) -> str:
        """Токен из ссылки последнего письма (`token=<...>`)."""
        text = self.last_text()
        marker = "token="
        start = text.find(marker)
        if start < 0:
            return ""
        return text[start + len(marker) :].split()[0]


class FakeEmailVerificationRepository(EmailVerificationRepository):
    """In-memory токены подтверждения: те же правила, что в SQL-адаптере."""

    def __init__(self, users: dict[UUID, User]) -> None:
        self._users = users
        self.tokens: list[EmailVerificationToken] = []
        #: created_at по хешу — основание кулдауна (аудит M1).
        self.created_at: dict[str, datetime] = {}
        #: Уборка протухших строк (аудит S6) — считаем вызовы.
        self.purged: list[datetime] = []

    async def create(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> None:
        self.tokens.append(
            EmailVerificationToken(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
            )
        )
        self.created_at[token_hash] = utc_now()

    async def get_by_token_hash(
        self, token_hash: str
    ) -> EmailVerificationToken | None:
        for token in self.tokens:
            if token.token_hash == token_hash:
                return token
        return None

    async def consume(self, token_hash: str, now: datetime) -> UUID | None:
        for index, token in enumerate(self.tokens):
            if token.token_hash != token_hash:
                continue
            if token.used_at is not None or token.expires_at <= now:
                return None
            self.tokens[index] = replace(token, used_at=now)
            return token.user_id
        return None

    async def invalidate_pending(
        self, user_id: UUID, now: datetime, keep_token_hash: str | None = None
    ) -> int:
        count = 0
        for index, token in enumerate(self.tokens):
            if token.user_id != user_id or token.used_at is not None:
                continue
            if keep_token_hash is not None and token.token_hash == keep_token_hash:
                continue
            self.tokens[index] = replace(token, used_at=now)
            count += 1
        return count

    async def invalidate(self, token_hash: str, now: datetime) -> None:
        for index, token in enumerate(self.tokens):
            if token.token_hash == token_hash and token.used_at is None:
                self.tokens[index] = replace(token, used_at=now)

    async def last_pending_issued_at(self, user_id: UUID) -> datetime | None:
        pending = [
            self.created_at.get(token.token_hash)
            for token in self.tokens
            if token.user_id == user_id and token.used_at is None
        ]
        issued = [moment for moment in pending if moment is not None]
        return max(issued) if issued else None

    async def purge_expired(self, cutoff: datetime) -> int:
        self.purged.append(cutoff)
        expired = [t for t in self.tokens if t.expires_at < cutoff]
        self.tokens = [t for t in self.tokens if t.expires_at >= cutoff]
        return len(expired)

    async def mark_user_verified(
        self, user_id: UUID, now: datetime
    ) -> User | None:
        user = self._users.get(user_id)
        if user is None or user.email_verified_at is not None:
            return None
        user.email_verified_at = now
        return user


def utc_now() -> datetime:
    """Единая точка «сейчас» для тестов (UTC, как в адаптере)."""
    return datetime.now(UTC)
