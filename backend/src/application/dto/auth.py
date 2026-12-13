"""DTO аутентификации (каркас Auth, веха 6).

password_hash не входит ни в один DTO: наружу хэш не отдаётся.
"""

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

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
    #: Легаси-поле контракта (фронт читает `is_admin`): не удаляется на шаге
    #: R2.x, но **вычисляется из роли**, а не из `users.is_admin`. Снятие поля
    #: из ответа — отдельный шаг вместе с правкой фронта.
    is_admin: bool = False
    #: Подтверждён ли email (задача 6.1a). Вычисляется из
    #: `users.email_verified_at`; отдельной колонки-флага нет.
    email_verified: bool = False

    @model_validator(mode="after")
    def _admin_flag_is_derived_from_role(self) -> "AuthUserRead":
        """`is_admin` в ответе — производное от роли (шаг R2.x)."""
        self.is_admin = self.role == UserRole.ADMIN
        return self


class AuthUserProfileRead(AuthUserRead):
    """Профиль текущего пользователя (GET /api/auth/me)."""

    telegram_id: int | None = None


class AccessTokenRead(BaseModel):
    """Ответ login/refresh: только access + пользователь.

    Refresh-токена здесь нет и не будет: он уходит исключительно в
    httpOnly-cookie (`Set-Cookie`). Тело ответа читается JS, поэтому
    появление `refresh_token` в JSON — регресс (проверяется тестом
    `test_auth_refresh_cookie.py`).
    """

    access_token: str
    token_type: str = "bearer"
    user: AuthUserRead


class VerifyEmailRequest(BaseModel):
    """Тело POST /api/auth/verify-email (задача 6.1a).

    Токен передаётся телом, а не в query: query-строка оседает в логах
    прокси/веб-сервера, а это одноразовый секрет.
    """

    token: str = Field(..., min_length=8, max_length=512)


class ResendVerificationRequest(BaseModel):
    """Тело POST /api/auth/resend-verification."""

    email: EmailStr


class EmailVerificationRead(BaseModel):
    """Ответ подтверждения email: токен наружу не возвращается."""

    email: str | None = None
    email_verified: bool = True
