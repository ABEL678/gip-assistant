"""Тесты Argon2-хэшера паролей (каркас Auth, веха 6)."""

from backend.src.adapters.security.argon2_password_hasher import (
    Argon2PasswordHasher,
)


def test_hash_and_verify():
    """hash() даёт необратимый хэш, verify() принимает верный пароль."""
    hasher = Argon2PasswordHasher()

    password_hash = hasher.hash("secret123")

    assert password_hash != "secret123"
    assert password_hash.startswith("$argon2")
    assert len(password_hash) <= 255
    assert hasher.verify("secret123", password_hash) is True


def test_verify_wrong_password():
    """Неверный пароль — False."""
    hasher = Argon2PasswordHasher()
    password_hash = hasher.hash("secret123")

    assert hasher.verify("secret124", password_hash) is False
    assert hasher.verify("", password_hash) is False


def test_same_password_different_hashes():
    """Соль: два хэша одного пароля различаются, оба валидны."""
    hasher = Argon2PasswordHasher()

    first = hasher.hash("secret123")
    second = hasher.hash("secret123")

    assert first != second
    assert hasher.verify("secret123", first) is True
    assert hasher.verify("secret123", second) is True
