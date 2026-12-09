"""DTO аутентификации (каркас Auth, веха 6).

password_hash не входит ни в один DTO: наружу хэш не отдаётся.
"""

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from backend.src.domain.value_objects.enums import UserRole


class RegisterRequest(BaseModel):
    """Регистрация по email и паролю."""

    name: str = Field(..., min_length=1, max_length=300)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """Вход по email и паролю."""

    email: EmailStr
    password: str


class AuthUserRead(BaseModel):
    """Пользователь в ответах auth-роутов (хэш пароля не отдаётся)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str | None = None
    role: UserRole
    is_admin: bool = False


class AuthUserProfileRead(AuthUserRead):
    """Профиль текущего пользователя (GET /api/auth/me)."""

    telegram_id: int | None = None


class TokenRead(BaseModel):
    """Ответ логина/refresh: access + refresh + пользователь."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: AuthUserRead


class RefreshRequest(BaseModel):
    """Тело POST /api/auth/refresh и /api/auth/logout."""

    refresh_token: str
