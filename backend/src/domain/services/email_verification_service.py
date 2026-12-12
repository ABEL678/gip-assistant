"""Подтверждение email (задача 6.1a).

Правила (основание — ТЗ 8.0 §2.6 «публичный контур только после Auth» и
`TASKS.md` §3 «Email-подтверждение — до старта пилота»; отдельных правил
подтверждения ТЗ не задаёт, поэтому выбрано минимально-инвазивное
поведение, см. записку `gip_email_confirmation.md`):

- токен одноразовый (гасится атомарно в репозитории);
- срок жизни — `Settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS` (24 ч);
- повторная выдача гасит прежние непогашенные токены;
- подтверждение email **не** меняет правила входа: неподтверждённый
  пользователь работает как раньше, а факт виден в ответах как
  `email_verified` (блокировка входа сломала бы учётки, созданные до шага,
  и была бы расширением правил Auth, которого ТЗ не требует);
- raw-токен не попадает ни в ответы API, ни в логи: он уходит только в
  письмо, а сервис пишет в лог лишь факт выдачи/погашения.
"""

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailPort
from backend.src.domain.ports.repositories import (
    EmailVerificationRepository,
    UserRepository,
)

logger = logging.getLogger(__name__)

#: Длина рандомной части токена (32 байта энтропии → 43 символа urlsafe).
_TOKEN_BYTES = 32

SUBJECT = "Подтверждение адреса электронной почты — ГИП-Ассистент"


class EmailVerificationError(Exception):
    """Базовая ошибка подтверждения email."""


class InvalidVerificationTokenError(EmailVerificationError):
    """Токен неизвестен, уже использован или погашен перевыпуском."""


class ExpiredVerificationTokenError(EmailVerificationError):
    """Срок действия токена истёк."""


def hash_token(raw_token: str) -> str:
    """SHA-256 (hex) от значения, отправленного в письме.

    Быстрый хеш без соли уместен: значение — 32 случайных байта, перебором
    его не восстановить, а соль на пользователя не нужна (уникальность
    токена и так даёт индекс).
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def build_verification_text(raw_token: str, link_base_url: str, ttl_hours: int) -> str:
    """Минимальный текст письма (plain text, без HTML-шаблонизатора)."""
    link = f"{link_base_url.rstrip('/')}/verify-email?token={raw_token}"
    return (
        "Здравствуйте!\n\n"
        "Вы зарегистрированы в ГИП-Ассистенте. Подтвердите адрес почты, "
        f"перейдя по ссылке (действует {ttl_hours} ч):\n\n"
        f"{link}\n\n"
        "Если регистрация не ваша — письмо можно проигнорировать: без "
        "подтверждения адрес не активируется.\n"
    )


class EmailVerificationService:
    """Выдача и погашение токенов подтверждения email."""

    def __init__(
        self,
        token_repo: EmailVerificationRepository,
        user_repo: UserRepository,
        email_port: EmailPort,
        ttl_hours: int = 24,
        link_base_url: str = "http://localhost:5173",
        now: datetime | None = None,
    ) -> None:
        self._token_repo = token_repo
        self._user_repo = user_repo
        self._email_port = email_port
        self._ttl = timedelta(hours=ttl_hours)
        self._ttl_hours = ttl_hours
        self._link_base_url = link_base_url
        self._now = now

    def _current_time(self) -> datetime:
        return self._now or datetime.now(UTC)

    async def send_verification(self, user: User) -> bool:
        """Выдать токен и отправить письмо. False — отправлять некуда.

        Письмо уходит через `EmailPort`; ошибки транспорта пробрасываются
        как `EmailDeliveryError` — решение о них принимает вызывающий код
        (регистрация не должна падать из-за почты).
        """
        if not user.email or user.email_verified:
            return False

        now = self._current_time()
        # Перевыпуск гасит прежние ссылки: живым остаётся ровно один токен.
        await self._token_repo.invalidate_pending(user.id, now)
        raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
        await self._token_repo.create(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + self._ttl,
        )
        await self._email_port.send(
            to=user.email,
            subject=SUBJECT,
            text=build_verification_text(
                raw_token, self._link_base_url, self._ttl_hours
            ),
        )
        # Только метаданные: сам токен в лог не попадает.
        logger.info(
            "Токен подтверждения email выдан: user_id=%s", user.id
        )
        return True

    async def confirm(self, raw_token: str) -> User:
        """Подтвердить адрес по токену.

        Raises:
            InvalidVerificationTokenError: токен неизвестен/использован.
            ExpiredVerificationTokenError: срок истёк.
        """
        now = self._current_time()
        token_hash = hash_token(raw_token)
        candidate = await self._token_repo.get_by_token_hash(token_hash)
        if candidate is None or candidate.is_used():
            raise InvalidVerificationTokenError("Ссылка недействительна")

        if candidate.is_expired(now):
            raise ExpiredVerificationTokenError("Срок действия ссылки истёк")

        user_id = await self._token_repo.consume(token_hash, now)
        if user_id is None:
            # Гонка: токен погасил параллельный запрос или он истёк между
            # чтением и UPDATE. Одноразовость решает репозиторий, не этот код.
            raise InvalidVerificationTokenError("Ссылка недействительна")

        user = await self._token_repo.mark_user_verified(user_id, now)
        if user is None:
            # Пользователя нет или адрес уже подтверждён ранее.
            user = await self._user_repo.get_by_id(user_id)
        if user is None:
            raise InvalidVerificationTokenError("Ссылка недействительна")
        logger.info("Email подтверждён: user_id=%s", user.id)
        return user

    async def resend(self, email: str) -> None:
        """Перевыпустить письмо по адресу — без оракула существования.

        Неизвестный адрес, telegram-учётка, уже подтверждённый адрес и отказ
        транспорта не различимы снаружи: роут отвечает 202 в любом случае
        (иначе эндпоинт стал бы проверкой «кто зарегистрирован»).
        """
        user = await self._user_repo.get_by_email(email)
        if user is None or user.email_verified or not user.is_active:
            return
        try:
            await self.send_verification(user)
        except Exception:  # noqa: BLE001 — анти-оракул: наружу ничего не течёт
            logger.warning(
                "Письмо подтверждения не отправлено повторно: user_id=%s",
                user.id,
            )
