"""Роуты аутентификации (каркас Auth, веха 6).

POST /api/auth/register            — регистрация по email и паролю
POST /api/auth/login               — вход: access в теле, refresh в httpOnly-cookie
POST /api/auth/refresh             — ротация refresh из cookie, access в теле
POST /api/auth/logout              — гашение cookie и записи refresh
GET  /api/auth/me                  — текущий пользователь (Bearer-токен)
POST /api/auth/verify-email        — подтверждение email по токену (6.1a)
POST /api/auth/resend-verification — повторная отправка письма (6.1a)

Refresh-токен в JSON не попадает никогда: только `Set-Cookie` (httpOnly),
см. `adapters/api/auth_cookies.py`.

Каркас: остальные эндпоинты публичны до вехи 6.
"""

import logging

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.auth_cookies import (
    clear_refresh_cookie,
    read_refresh_cookie,
    set_refresh_cookie,
)
from backend.src.adapters.api.dependencies import (
    AuthServiceDep,
    CurrentUserDep,
    EmailVerificationServiceDep,
    PasswordHasherDep,
    SettingsDep,
    TokenServiceDep,
    UserRepoDep,
)
from backend.src.adapters.api.origin_guard import ensure_trusted_origin
from backend.src.application.dto.auth import (
    AccessTokenRead,
    AuthUserProfileRead,
    AuthUserRead,
    EmailVerificationRead,
    LoginRequest,
    RegisterRequest,
    ResendVerificationRequest,
    VerifyEmailRequest,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailDeliveryError
from backend.src.domain.ports.token_service_port import InvalidTokenError
from backend.src.domain.services.email_verification_service import (
    ExpiredVerificationCodeError,
    InvalidVerificationCodeError,
    VerificationCodeBlockedError,
)
from backend.src.domain.value_objects.enums import UserRole

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Единый detail: не раскрывает, что именно неверно (email / пароль / активность).
_INVALID_CREDENTIALS = "Неверный email или пароль"
_EMAIL_TAKEN = "Пользователь с таким email уже зарегистрирован"
_INVALID_VERIFICATION = "Код неверен или больше не действует — запросите новое письмо"
_EXPIRED_VERIFICATION = "Срок действия кода истёк — запросите новое письмо"
# Единый detail для «нет cookie» и «cookie недействительна»: не раскрывает,
# был ли токен вообще (тот же принцип, что у логина).
_REFRESH_REQUIRED = "Требуется повторный вход"


@router.post(
    "/register",
    response_model=AuthUserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация по email и паролю",
)
async def register(
    request: Request,
    payload: RegisterRequest,
    user_repo: UserRepoDep,
    password_hasher: PasswordHasherDep,
    verification: EmailVerificationServiceDep,
    app_settings: SettingsDep,
) -> AuthUserRead:
    """Создать учётную запись по email и паролю.

    Источник проверяется как и на остальных auth-эндпоинтах (аудит M-1):
    при `SameSite=None` чужой сайт иначе мог бы завести учётку «за жертву»;
    при `Lax/Strict` проверка не выполняется.
    """
    ensure_trusted_origin(request, app_settings)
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
    response_model=AccessTokenRead,
    summary="Вход по email и паролю",
)
async def login(
    request: Request,
    payload: LoginRequest,
    user_repo: UserRepoDep,
    password_hasher: PasswordHasherDep,
    token_service: TokenServiceDep,
    response: Response,
    app_settings: SettingsDep,
) -> AccessTokenRead:
    """Вход: access-токен — в теле, refresh — в httpOnly-cookie.

    Повторный вход выставляет новую cookie (старая запись refresh в БД
    остаётся живой до TTL — она одноразовая и будет погашена при первом
    использовании/ротации).

    Источник проверяется до проверки пароля (аудит M-1, login-CSRF): при
    `SameSite=None` чужой сайт иначе мог бы залогинить жертву под своей
    учётной записью и дальше читать её действия в своей сессии. При
    `Lax/Strict` проверка не выполняется — поведение прежнее.
    """
    ensure_trusted_origin(request, app_settings)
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

    set_refresh_cookie(
        response, token_service.create_refresh_token(user.id), app_settings
    )
    return AccessTokenRead(
        access_token=token_service.create_access_token(user.id),
        token_type="bearer",
        user=AuthUserRead.model_validate(user, from_attributes=True),
    )


@router.post(
    "/refresh",
    response_model=AccessTokenRead,
    summary="Обновить access по refresh-cookie (ротация)",
)
async def refresh(
    request: Request,
    response: Response,
    auth_service: AuthServiceDep,
    app_settings: SettingsDep,
) -> AccessTokenRead:
    """Обменять refresh-cookie на новый access; cookie ротируется.

    Тела у запроса нет: единственный источник refresh-токена — cookie
    (Path ограничен auth-роутером). Старый токен гасится атомарно
    (`revoke_if_absent`), повторное использование даёт 401.

    При `SameSite=None` (кросс-origin) cookie прикладывается к запросу с
    любого сайта, поэтому источник проверяется отдельно — `ensure_trusted_origin`
    (403 на чужой `Origin`). При `Lax/Strict` ведёт себя как раньше.
    """
    ensure_trusted_origin(request, app_settings)
    token = read_refresh_cookie(request, app_settings)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_REFRESH_REQUIRED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        issued = await auth_service.refresh(token)
    except InvalidTokenError as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_REFRESH_REQUIRED,
            headers={"WWW-Authenticate": "Bearer"},
        ) from err
    set_refresh_cookie(response, issued.refresh_token, app_settings)
    return AccessTokenRead(
        access_token=issued.access_token,
        token_type="bearer",
        user=AuthUserRead.model_validate(issued.user, from_attributes=True),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Выход: гашение refresh-cookie и записи в БД",
)
async def logout(
    request: Request,
    response: Response,
    auth_service: AuthServiceDep,
    app_settings: SettingsDep,
) -> None:
    """Погасить cookie и серверную запись refresh. Ответ всегда 204.

    Cookie гасится даже при отсутствии/невалидности токена: клиент не должен
    остаться с «вечной» нерабочей cookie, а 204 не даёт oracle «был ли токен».

    Cookie гасится и при сбое серверной ревокации (F-3): недоступная БД не
    должна оставлять пользователя с живой refresh-cookie, которую он уже не
    может погасить (фронт локальную сессию к этому моменту почистил). Цена
    такого решения — запись в `revoked_tokens` может остаться живой до TTL;
    это фиксируется в логе warning'ом без значения токена.

    Источник запроса проверяется **до** ревокации (`ensure_trusted_origin`):
    иначе чужой сайт мог бы разлогинить пользователя кросс-origin запросом
    при `SameSite=None`.
    """
    ensure_trusted_origin(request, app_settings)
    token = read_refresh_cookie(request, app_settings)
    try:
        if token:
            await auth_service.logout(token)
    except Exception:  # F-3: logout обязан вернуть 204 в любом случае
        logger.warning(
            "logout: серверная ревокация refresh не выполнена (СУБД) — "
            "запись в revoked_tokens могла остаться живой до истечения TTL; "
            "cookie клиенту погашена",
            exc_info=True,
        )
    finally:
        clear_refresh_cookie(response, app_settings)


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
    summary="Подтвердить email по коду из письма",
)
async def verify_email(
    payload: VerifyEmailRequest,
    verification: EmailVerificationServiceDep,
) -> EmailVerificationRead:
    """Погасить одноразовый код и выставить факт подтверждения.

    Код приходит **телом** POST, а не в query-строке и не в ссылке: URL
    оседает в логах прокси/веб-сервера и в истории браузера, а это
    одноразовый секрет (решение владельца «вход по коду вместо ссылки»).

    Пара «email + код» нужна потому, что код короткий (6 цифр): он не
    уникален сам по себе, поэтому ищется среди выданных конкретному
    пользователю. Неизвестный адрес, отсутствие живой выдачи, неверный код и
    исчерпание попыток неразличимы снаружи (один 400) — иначе эндпоинт стал
    бы проверкой «кто зарегистрирован»; просрочка отдельно (410), потому что
    пользователю надо понять, что письмо пора запросить заново.
    """
    try:
        user = await verification.confirm_by_code(str(payload.email), payload.code)
    except ExpiredVerificationCodeError as err:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=_EXPIRED_VERIFICATION,
        ) from err
    except (
        InvalidVerificationCodeError,
        VerificationCodeBlockedError,
    ) as err:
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
