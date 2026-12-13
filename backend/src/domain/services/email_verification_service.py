"""Подтверждение email по короткому коду (задача 6.1a, шаг «вход по коду»).

Решение владельца 15.12.2026: отказываемся от токена в query-URL письма и
переходим на код. Причины, зафиксированные в записке
`_analysis/gip_auth_hardening.md`:

- ссылка с токеном уезжает в Referer, историю браузера, логи прокси и в
  антивирусные сканеры почты (те делают GET по ссылке и «съедают»
  одноразовый токен до пользователя);
- страницы `/verify-email?token=…` во фронте вообще не было, т.е. путь был
  нерабочим end-to-end;
- код вводится на сайте и уходит телом POST — секрет не попадает в URL.

Правила (основание — ТЗ 8.0 §2.6 «публичный контур только после Auth» и
`TASKS.md` §3; отдельных правил подтверждения ТЗ не задаёт):

- код одноразовый, гасится атомарно в репозитории (тот же предикат, что был
  у токена: `used_at IS NULL AND expires_at > now`);
- срок жизни — `Settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS` (24 ч);
- число попыток ввода ограничено `Settings.EMAIL_VERIFICATION_MAX_ATTEMPTS`
  (5): при исчерпании код гасится, нужен новый запрос письма. Иначе 6 цифр
  перебираются за 10^6 запросов, а при утечке хеша — офлайн;
- в БД лежит HMAC-SHA256 от кода (ключ — `verification_code_secret`), не
  сырой код и не «голый» sha256: 6 цифр — это 10^6 вариантов, такой хеш
  восстанавливается перебором за секунды, а с ключом нужен ещё и секрет
  сервера;
- повторная выдача гасит прежние непогашенные коды, но **только после**
  успешной отправки письма (аудит, M2);
- повторная выдача ограничена кулдауном
  `Settings.EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS` на пользователя
  (аудит, M1);
- подтверждение email **не** меняет правила входа (см. историю шага);
- ни код, ни его хеш не попадают ни в ответы API, ни в логи: сервис пишет
  только факт выдачи/погашения и `user_id`.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailDeliveryError, EmailPort
from backend.src.domain.ports.repositories import (
    EmailVerificationRepository,
    UserRepository,
)

logger = logging.getLogger(__name__)

#: Длина кода в цифрах. 6 — компромисс: вводится с телефона без ошибок,
#: а перебор ограничен лимитом попыток и TTL, не энтропией.
CODE_DIGITS = 6
_CODE_MODULUS = 10**CODE_DIGITS

SUBJECT = "Подтверждение адреса электронной почты — ГИП-Ассистент"


class EmailVerificationError(Exception):
    """Базовая ошибка подтверждения email."""


class InvalidVerificationCodeError(EmailVerificationError):
    """Код неверен, неизвестен, уже использован или погашен перевыпуском."""


class VerificationCodeBlockedError(EmailVerificationError):
    """Исчерпан лимит попыток ввода — код заблокирован."""


class ExpiredVerificationCodeError(EmailVerificationError):
    """Срок действия кода истёк."""


def generate_code() -> str:
    """Случайный код из `CODE_DIGITS` цифр (ведущие нули сохраняются)."""
    return f"{secrets.randbelow(_CODE_MODULUS):0{CODE_DIGITS}d}"


def hash_code(user_id: UUID, code: str, secret: str) -> str:
    """HMAC-SHA256 (hex) от кода, привязанный к пользователю.

    - Ключ (`secret`) делает хеш бесполезным без секрета сервера: 6 цифр
      перебираются офлайн за секунды, если хешировать без ключа.
    - `user_id` в сообщении снимает коллизии: два пользователя с одинаковым
      кодом получают разные хеши, поэтому уникальный индекс по `token_hash`
      продолжает работать как задумано.
    """
    message = f"{user_id}:{code}".encode()
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def build_verification_text(
    code: str, base_url: str, ttl_hours: int, max_attempts: int
) -> str:
    """Минимальный текст письма (plain text, без HTML-шаблонизатора).

    Ссылки с токеном в письме больше нет: только код и адрес страницы, где
    его вводят. Ссылка на сайт без секрета безопасна (её открытие сканером
    почты ничего не гасит).
    """
    site = base_url.rstrip("/")
    where = (
        f"Откройте {site}/verify-email и введите код." if site else "Введите код на сайте."
    )
    return (
        "Здравствуйте!\n\n"
        "Вы зарегистрированы в ГИП-Ассистенте. Подтвердите адрес почты кодом "
        f"из этого письма (действует {ttl_hours} ч):\n\n"
        f"    {code}\n\n"
        f"{where}\n"
        f"Код одноразовый, попыток ввода — не больше {max_attempts}.\n\n"
        "Если регистрация не ваша — письмо можно проигнорировать: без "
        "подтверждения адрес не активируется.\n"
    )


class EmailVerificationService:
    """Выдача кодов подтверждения email и их погашение."""

    def __init__(
        self,
        token_repo: EmailVerificationRepository,
        user_repo: UserRepository,
        email_port: EmailPort,
        ttl_hours: int = 24,
        link_base_url: str = "",
        resend_cooldown_seconds: int = 60,
        retention_days: int = 30,
        max_attempts: int = 5,
        code_secret: str = "",
        now: datetime | None = None,
    ) -> None:
        self._token_repo = token_repo
        self._user_repo = user_repo
        self._email_port = email_port
        self._ttl = timedelta(hours=ttl_hours)
        self._ttl_hours = ttl_hours
        self._link_base_url = link_base_url
        self._resend_cooldown = timedelta(seconds=max(resend_cooldown_seconds, 0))
        self._retention = timedelta(days=max(retention_days, 1))
        self._max_attempts = max(max_attempts, 1)
        self._code_secret = code_secret
        self._now = now

    def _current_time(self) -> datetime:
        return self._now or datetime.now(UTC)

    async def send_verification(self, user: User) -> bool:
        """Выдать код и отправить письмо. False — отправлять некуда.

        Порядок шагов (аудит M2): создать код → отправить письмо →
        погасить прежние. При отказе транспорта письмо не ушло, поэтому
        гасится только что созданный код, а прежний остаётся рабочим.
        Ошибки транспорта пробрасываются как `EmailDeliveryError` —
        решение о них принимает вызывающий код (регистрация не должна падать
        из-за почты).
        """
        if not user.email or user.email_verified:
            return False

        now = self._current_time()
        # Уборка давно протухших строк не влияет на текущую выдачу: предикат
        # `expires_at < cutoff` не задевает ни один живой код.
        await self._token_repo.purge_expired(now - self._retention)

        raw_code = generate_code()
        code_hash = hash_code(user.id, raw_code, self._code_secret)
        await self._token_repo.create(
            user_id=user.id,
            token_hash=code_hash,
            expires_at=now + self._ttl,
        )
        try:
            await self._email_port.send(
                to=user.email,
                subject=SUBJECT,
                text=build_verification_text(
                    raw_code,
                    self._link_base_url,
                    self._ttl_hours,
                    self._max_attempts,
                ),
            )
        except EmailDeliveryError:
            # Письмо не ушло: компенсируем выдачу, прежние коды не трогаем
            # (они остаются живыми — это и есть правка M2).
            await self._token_repo.invalidate(code_hash, now)
            logger.warning(
                "Письмо подтверждения не отправлено: user_id=%s", user.id
            )
            raise

        # Письмо ушло — теперь живым остаётся ровно один код.
        await self._token_repo.invalidate_pending(
            user.id, now, keep_token_hash=code_hash
        )
        # Только метаданные: сам код в лог не попадает.
        logger.info("Код подтверждения email выдан: user_id=%s", user.id)
        return True

    async def confirm_by_code(self, email: str, code: str) -> User:
        """Подтвердить адрес по паре «email + код».

        Код короткий и не уникален глобально, поэтому ищется среди выдач
        конкретного пользователя: сначала адрес, затем его живая выдача.

        Raises:
            InvalidVerificationCodeError: адрес неизвестен/уже подтверждён,
                живой выдачи нет, код неверен или уже использован.
            ExpiredVerificationCodeError: срок действия кода истёк.
            VerificationCodeBlockedError: исчерпан лимит попыток ввода.
        """
        now = self._current_time()
        user = await self._user_repo.get_by_email(email)
        if user is None or user.email_verified:
            # Не различаем «нет такого адреса» и «нет живой выдачи»: иначе
            # эндпоинт стал бы проверкой «кто зарегистрирован».
            raise InvalidVerificationCodeError("Код неверен или не действует")

        candidate = await self._token_repo.get_pending_for_user(user.id)
        if candidate is None:
            raise InvalidVerificationCodeError("Код неверен или не действует")

        if candidate.is_expired(now):
            raise ExpiredVerificationCodeError("Срок действия кода истёк")
        if candidate.is_blocked(self._max_attempts):
            logger.warning(
                "Код подтверждения заблокирован лимитом попыток: user_id=%s",
                user.id,
            )
            raise VerificationCodeBlockedError("Исчерпан лимит попыток ввода")

        code_hash = hash_code(user.id, code, self._code_secret)
        if not hmac.compare_digest(code_hash, candidate.token_hash):
            attempts = await self._token_repo.register_failed_attempt(
                candidate.token_hash, now, self._max_attempts
            )
            if attempts >= self._max_attempts:
                # Репозиторий уже погасил код: повторный ввод не пройдёт,
                # нужен новый запрос письма.
                logger.warning(
                    "Код подтверждения заблокирован после %s неудачных "
                    "попыток: user_id=%s",
                    attempts,
                    user.id,
                )
                raise VerificationCodeBlockedError(
                    "Исчерпан лимит попыток ввода"
                )
            raise InvalidVerificationCodeError("Код неверен или не действует")

        user_id = await self._token_repo.consume(candidate.token_hash, now)
        if user_id is None:
            # Гонка: код погасил параллельный запрос или он истёк между
            # чтением и UPDATE. Одноразовость решает репозиторий, не этот код.
            raise InvalidVerificationCodeError("Код неверен или не действует")

        verified = await self._token_repo.mark_user_verified(user_id, now)
        if verified is None:
            # Пользователя нет или адрес уже подтверждён ранее.
            verified = await self._user_repo.get_by_id(user_id)
        if verified is None:
            raise InvalidVerificationCodeError("Код неверен или не действует")
        logger.info("Email подтверждён: user_id=%s", verified.id)
        return verified

    async def _is_cooling_down(self, user_id: UUID) -> bool:
        """Кулдаун повторной выдачи (аудит M1).

        Считаются только **живые** выдачи: если прошлое письмо не ушло
        (код погашен компенсацией), попытку можно повторить сразу — иначе
        пользователь, у которого упал SMTP, ждал бы кулдаун впустую.
        """
        if self._resend_cooldown <= timedelta(0):
            return False
        last_issued = await self._token_repo.last_pending_issued_at(user_id)
        if last_issued is None:
            return False
        return self._current_time() - last_issued < self._resend_cooldown

    async def resend(self, email: str) -> None:
        """Перевыпустить письмо по адресу — без оракула существования.

        Неизвестный адрес, telegram-учётка, уже подтверждённый адрес, кулдаун
        и отказ транспорта не различимы снаружи: роут отвечает 202 в любом
        случае (иначе эндпоинт стал бы проверкой «кто зарегистрирован»).
        """
        user = await self._user_repo.get_by_email(email)
        if user is None or user.email_verified or not user.is_active:
            return
        if await self._is_cooling_down(user.id):
            # Тихий выход: наружу по-прежнему 202, живой код не погашен.
            logger.info(
                "Повторная выдача подтверждения подавлена кулдауном: user_id=%s",
                user.id,
            )
            return
        try:
            await self.send_verification(user)
        except EmailDeliveryError:
            # Анти-оракул: наружу ничего не течёт; факт уже залогирован в
            # `send_verification` вместе с компенсацией выдачи.
            logger.warning(
                "Письмо подтверждения не отправлено повторно: user_id=%s",
                user.id,
            )
        except Exception:  # noqa: BLE001 — анти-оракул, но с диагностикой
            # Прочие сбои (БД, опечатка) раньше маскировались под «письмо не
            # ушло»; теперь они видны в логе с traceback (аудит, S1).
            logger.exception(
                "Сбой повторной выдачи подтверждения email: user_id=%s",
                user.id,
            )
