"""Argon2-реализация PasswordHasherPort (Auth-каркас, веха 6)."""

from passlib.context import CryptContext

from backend.src.domain.ports.password_hasher_port import PasswordHasherPort


class Argon2PasswordHasher(PasswordHasherPort):
    """Хэширование паролей через Argon2id (passlib)."""

    def __init__(self) -> None:
        self._context = CryptContext(schemes=["argon2"], deprecated="auto")

    def hash(self, password: str) -> str:
        """Захэшировать пароль (соль генерируется внутри)."""
        return self._context.hash(password)

    def verify(self, password: str, password_hash: str) -> bool:
        """Проверить пароль против хэша."""
        return self._context.verify(password, password_hash)
