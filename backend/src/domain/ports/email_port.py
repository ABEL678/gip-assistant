"""Порт отправки email (задача 6.1a «Email-подтверждение»).

Транспорт (SMTP или заглушка) — в адаптере
`backend.src.adapters.notifications.email_sender`. Домен зависит только от
этого интерфейса и не знает ни про SMTP, ни про настройки окружения.
"""

from abc import ABC, abstractmethod


class EmailDeliveryError(Exception):
    """Письмо не отправлено (транспорт недоступен/отказал)."""


class EmailPort(ABC):
    """Отправка одного текстового письма."""

    @abstractmethod
    async def send(self, to: str, subject: str, text: str) -> None:
        """Отправить письмо.

        Args:
            to: адрес получателя.
            subject: тема.
            text: тело (plain text; может содержать секрет из письма).

        Raises:
            EmailDeliveryError: транспорт не сконфигурирован или отказал.
        """
