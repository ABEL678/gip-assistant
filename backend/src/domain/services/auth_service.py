"""Refresh/logout бизнес-логика (шаг 6.1)."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import (
    RevokedTokenRepository,
    UserRepository,
)
from backend.src.domain.ports.token_service_port import (
    InvalidTokenError,
    TokenServicePort,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssuedTokens:
    """Пара токенов и пользователь для ответа auth-роутов."""

    user: User
    access_token: str
    refresh_token: str


class AuthService:
    """Ротация refresh и ревокация при logout."""

    def __init__(
        self,
        token_service: TokenServicePort,
        revoked_repo: RevokedTokenRepository,
        user_repo: UserRepository,
    ) -> None:
        self._token_service = token_service
        self._revoked_repo = revoked_repo
        self._user_repo = user_repo

    async def refresh(self, refresh_token: str) -> IssuedTokens:
        """Обменять refresh на новую пару; старый jti — атомарно single-use."""
        claims = self._token_service.decode_refresh_token(refresh_token)
        user = await self._user_repo.get_by_id(claims.user_id)
        if user is None or not user.is_active:
            raise InvalidTokenError("Токен недействителен")

        claimed = await self._revoked_repo.revoke_if_absent(
            jti=claims.jti,
            user_id=user.id,
            token_type="refresh",
            expires_at=claims.expires_at,
            reason="rotation",
        )
        if not claimed:
            raise InvalidTokenError("Токен недействителен")

        issued = IssuedTokens(
            user=user,
            access_token=self._token_service.create_access_token(user.id),
            refresh_token=self._token_service.create_refresh_token(user.id),
        )
        await self._revoked_repo.delete_expired(datetime.now(UTC))
        return issued

    async def logout(self, refresh_token: str) -> None:
        """Ревокировать refresh; невалидный токен — тихо игнорировать (204)."""
        try:
            claims = self._token_service.decode_refresh_token(refresh_token)
        except InvalidTokenError:
            logger.info("Logout с недействительным refresh-токеном")
            return

        await self._revoked_repo.revoke_if_absent(
            jti=claims.jti,
            user_id=claims.user_id,
            token_type="refresh",
            expires_at=claims.expires_at,
            reason="logout",
        )
        await self._revoked_repo.delete_expired(datetime.now(UTC))
