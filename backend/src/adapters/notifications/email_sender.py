"""SMTP-адаптер порта `EmailPort` (задача 6.1a «Email-подтверждение»).

До этого шага почтового адаптера в проекте не было (уведомления шли только
в Telegram), поэтому порт `domain/ports/email_port.py` введён этим шагом —
по образцу `storage_port`/`token_service_port`: домен зависит от интерфейса,
транспорт собран здесь.

Правила:
- тема/тело и адрес получателя попадают в письмо, но **не в лог**:
  в письме подтверждения лежит секрет-токен, а логи уходят в общий журнал;
- синхронный `smtplib` вызывается в отдельном потоке, чтобы не блокировать
  event loop FastAPI;
- незаполненный `SMTP_HOST` — это отказ транспорта (`EmailDeliveryError`),
  а не тихий «отправлено»: иначе письмо терялось бы без следов.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from backend.src.domain.ports.email_port import EmailDeliveryError, EmailPort

logger = logging.getLogger(__name__)


class SmtpEmailSender(EmailPort):
    """Отправка писем через SMTP (настройки — только из окружения/.env)."""

    def __init__(
        self,
        host: str,
        port: int = 587,
        user: str = "",
        password: str = "",
        sender: str = "noreply@gip-assistant.ru",
        use_tls: bool = True,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._sender = sender
        self._use_tls = use_tls
        self._timeout = timeout_seconds

    async def send(self, to: str, subject: str, text: str) -> None:
        if not self._host:
            raise EmailDeliveryError("SMTP не настроен: SMTP_HOST пуст")

        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)

        try:
            await asyncio.to_thread(self._send_sync, message)
        except (OSError, smtplib.SMTPException) as err:
            # Наружу — только факт отказа и тип исключения: текст письма и
            # учётные данные в сообщение об ошибке не попадают.
            logger.warning(
                "SMTP: письмо не отправлено (%s)", type(err).__name__
            )
            raise EmailDeliveryError("SMTP: отправка не удалась") from err

        logger.info("SMTP: письмо отправлено")

    def _send_sync(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
            if self._use_tls:
                smtp.starttls()
            if self._user:
                smtp.login(self._user, self._password)
            smtp.send_message(message)
