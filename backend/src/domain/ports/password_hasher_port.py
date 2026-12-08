"""Порт хэширования паролей (Auth-каркас, веха 6)."""

from abc import ABC, abstractmethod


class PasswordHasherPort(ABC):
    """Необратимое хэширование паролей (Argon2)."""

    @abstractmethod
    def hash(self, password: str) -> str:
        """Захэшировать пароль. Результат — значение для users.password_hash."""

    @abstractmethod
    def verify(self, password: str, password_hash: str) -> bool:
        """Проверить пароль против хэша."""
