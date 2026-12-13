"""Модель EmailVerificationToken (таблица email_verification_tokens).

Задача 6.1a «Email-подтверждение». Одноразовые токены подтверждения email.

Почему отдельная таблица, а не колонки `users`:
- `users` — объект, который перезаписывается `UserRepository.save()` через
  `merge()`; колонка-токен в `users` сбрасывалась бы в NULL любым сохранением
  доменного `User` без токена (молча отменяя висящее подтверждение);
- журнал выдач позволяет отличить «ссылка протухла» от «ссылка уже
  использована» и не оставляет в `users` секретов даже в виде хеша.

Хранится только HMAC-SHA256 от кода: сам код есть лишь в письме и в памяти
запроса, поэтому утечка дампа БД не даёт подтвердить чужой адрес (6 цифр
перебираются офлайн за секунды, если хешировать без ключа).
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class EmailVerificationTokenModel(Base):
    """Выданный токен подтверждения email (одноразовый, с TTL)."""

    __tablename__ = "email_verification_tokens"
    __table_args__ = (
        # Поиск при подтверждении идёт только по хешу; уникальность не даёт
        # двум выдачам столкнуться на одном значении.
        Index(
            "uq_email_verification_tokens_token_hash",
            "token_hash",
            unique=True,
        ),
        Index("ix_email_verification_tokens_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    # CASCADE: токены — принадлежность пользователя, без него они не нужны.
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: SHA-256 (hex) от значения из письма; raw-токен в БД не хранится.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    #: Момент использования (одноразовость); NULL — токен ещё не погашен.
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    #: Неудачные попытки ввода кода. Хранится в БД, а не в памяти процесса:
    #: перезапуск не должен обнулять лимит перебора 6 цифр.
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
