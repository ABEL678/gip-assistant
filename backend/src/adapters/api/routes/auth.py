"""Роуты аутентификации (каркас Auth, веха 6).

POST /api/auth/register            — регистрация по email и паролю
POST /api/auth/login               — вход, выдаёт JWT access-токен
GET  /api/auth/me                  — текущий пользователь (Bearer-токен)
POST /api/auth/verify-email        — подтверждение email по токену (6.1a)
POST /api/auth/resend-verification — повторная отправка письма (6.1a)

Каркас: остальные эндпоинты публичны до вехи 6.
"""

import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    AuthServiceDep,
    CurrentUserDep,
    EmailVerificationServiceDep,
    PasswordHasherDep,
    TokenServiceDep,
    UserRepoDep,
)
from backend.src.application.dto.auth import (
    AuthUserProfileRead,
    AuthUserRead,
    EmailVerificationRead,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationRequest,
    TokenRead,
    VerifyEmailRequest,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailDeliveryError
from backend.src.domain.ports.token_service_port import InvalidTokenError
from backend.src.domain.services.email_verification_service import (
    ExpiredVerificationTokenError,
    InvalidVerificationTokenError,
)
from backend.src.domain.value_objects.enums import UserRole

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Единый detail: не раскрывает, что именно неверно (email / пароль / активность).
_INVALID_CREDENTIALS = "Неверный email или пароль"
_EMAIL_TAKEN = "Пользователь с таким email уже зарегистрирован"
_INVALID_VERIFICATION = "Ссылка недействительна или уже использована"
_EXPIRED_VERIFICATION = "Срок действия ссылки истёк"


@router.post(
    "/register",
    response_model=AuthUserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация по email и паролю",
)
async def register(
    payload: RegisterRequest,
    user_repo: UserRepoDep,
    password_hasher: PasswordHasherDep,
    verification: EmailVerificationServiceDep,
) -> AuthUserRead:
    email = str(payload.email)
    if await user_repo.get_by_email(email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_EMAIL_TAKEN,
        )

    user = User(
        name=payload.name,
        email=email,
        role=UserRole.OBSERVER,
        password_hash=password_hasher.hash(payload.password),
    )
    try:
        saved = await user_repo.save(user)
    except IntegrityError as err:
        # Гонка: email занят параллельным запросом (частичный уникальный индекс).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_EMAIL_TAKEN,
        ) from err

    # Учётная запись создаётся независимо от почты: отказ транспорта — это
    # warning в лог (и повтор через /resend-verification), а не 500, после
    # которого пользователь остался бы без учётки. Токен в лог не попадает.
    try:
        await verification.send_verification(saved)
    except EmailDeliveryError:
        logger.warning(
            "Письмо подтверждения не отправлено при регистрации: user_id=%s",
            saved.id,
        )
    return AuthUserRead.model_validate(saved, from_attributes=True)


@router.post(
    "/login",
    response_model=TokenRead,
    summary="Вход по email и паролю",
)
async def login(
    payload: LoginRequest,
    user_repo: UserRepoDep,
    password_hasher: PasswordHasherDep,
    token_service: TokenServiceDep,
) -> TokenRead:
    user = await user_repo.get_by_email(str(payload.email))
    if (
        user is None
        or not user.password_hash
        or not password_hasher.verify(payload.password, user.password_hash)
        or not user.is_active
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_CREDENTIALS,
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenRead(
        access_token=token_service.create_access_token(user.id),
        refresh_token=token_service.create_refresh_token(user.id),
        token_type="bearer",
        user=AuthUserRead.model_validate(user, from_attributes=True),
    )


@router.post(
    "/refresh",
    response_model=TokenRead,
    summary="Обновить пару токенов (ротация refresh)",
)
async def refresh(
    payload: RefreshRequest,
    auth_service: AuthServiceDep,
) -> TokenRead:
    try:
        issued = await auth_service.refresh(payload.refresh_token)
    except InvalidTokenError as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется повторный вход",
            headers={"WWW-Authenticate": "Bearer"},
        ) from err
    return TokenRead(
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        token_type="bearer",
        user=AuthUserRead.model_validate(issued.user, from_attributes=True),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Выход с ревокацией refresh",
)
async def logout(
    payload: RefreshRequest,
    auth_service: AuthServiceDep,
) -> None:
    await auth_service.logout(payload.refresh_token)


@router.get(
    "/me",
    response_model=AuthUserProfileRead,
    summary="Текущий пользователь",
)
async def read_current_user(current_user: CurrentUserDep) -> AuthUserProfileRead:
    return AuthUserProfileRead.model_validate(
        current_user, from_attributes=True
    )


@router.post(
    "/verify-email",
    response_model=EmailVerificationRead,
    summary="Подтвердить email по токену из письма",
)
async def verify_email(
    payload: VerifyEmailRequest,
    verification: EmailVerificationServiceDep,
) -> EmailVerificationRead:
    """Погасить одноразовый токен и выставить факт подтверждения.

    Токен — единственный идентификатор запроса (авторизация не нужна: письмо
    открывают из клиента почты). Повторное использование даёт 400, просрочка —
    410: пользователю нужно понять, что письмо надо запросить заново.
    Ответ не содержит токена и не различает «чужая ссылка» / «мусор».
    """
    try:
        user = await verification.confirm(payload.token)
    except ExpiredVerificationTokenError as err:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=_EXPIRED_VERIFICATION,
        ) from err
    except InvalidVerificationTokenError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_INVALID_VERIFICATION,
        ) from err

    return EmailVerificationRead(
        email=user.email, email_verified=user.email_verified
    )


@router.post(
    "/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Повторно отправить письмо подтверждения",
)
async def resend_verification(
    payload: ResendVerificationRequest,
    verification: EmailVerificationServiceDep,
) -> None:
    """Выдать новый токен и отправить письмо ещё раз.

    Ответ всегда 202: и для неизвестного адреса, и для уже подтверждённого, и
    при отказе SMTP. Иначе эндпоинт стал бы проверкой «кто зарегистрирован»
    (перебор адресов) — это тот же принцип, что единый detail логина.
    """
    await verification.resend(str(payload.email))
