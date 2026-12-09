"""Общие тестовые auth-заглушки для роут-тестов (шаг 6.1)."""

from fastapi import FastAPI

from backend.src.adapters.api.access import enforce_ownership
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole

# Admin по умолчанию: существующие тесты проверяют бизнес-логику, не роли.
TEST_USER = User(
    name="Тестовый пользователь",
    email="test@example.com",
    role=UserRole.GIP,
    is_admin=True,
)


def apply_auth_overrides(app: FastAPI, user: User | None = None) -> None:
    """Замокать JWT и owner-guard для тестового приложения."""
    app.dependency_overrides[get_current_user] = lambda: user or TEST_USER
    app.dependency_overrides[enforce_ownership] = lambda: None
