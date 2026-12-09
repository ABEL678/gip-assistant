"""Порт выпуска/проверки access/refresh-токенов (Auth, веха 6)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class InvalidTokenError(Exception):
    """Токен недействителен: подпись, срок действия, тип payload."""


@dataclass(frozen=True)
class RefreshTokenClaims:
    """Проверенный refresh-токен."""

    user_id: UUID
    jti: UUID
    expires_at: datetime


class TokenServicePort(ABC):
    """JWT access/refresh-токены."""

    @abstractmethod
    def create_access_token(self, user_id: UUID) -> str:
        """Выпустить access-токен для пользователя."""

    @abstractmethod
    def decode_access_token(self, token: str) -> UUID:
        """Проверить access-токен и вернуть ID пользователя.

        Бросает InvalidTokenError, если токен недействителен.
        """

    @abstractmethod
    def create_refresh_token(self, user_id: UUID) -> str:
        """Выпустить refresh-токен (type=refresh, jti)."""

    @abstractmethod
    def decode_refresh_token(self, token: str) -> RefreshTokenClaims:
        """Проверить refresh-токен и вернуть claims.

        Бросает InvalidTokenError, если токен недействителен.
        """
