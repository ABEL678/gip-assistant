"""Порт выпуска/проверки access-токенов (Auth-каркас, веха 6)."""

from abc import ABC, abstractmethod
from uuid import UUID


class InvalidTokenError(Exception):
    """Токен недействителен: подпись, срок действия, тип payload."""


class TokenServicePort(ABC):
    """JWT access-токены."""

    @abstractmethod
    def create_access_token(self, user_id: UUID) -> str:
        """Выпустить access-токен для пользователя."""

    @abstractmethod
    def decode_access_token(self, token: str) -> UUID:
        """Проверить токен и вернуть ID пользователя.

        Бросает InvalidTokenError, если токен недействителен.
        """
