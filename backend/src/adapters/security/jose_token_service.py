"""JWT-реализация TokenServicePort (python-jose, Auth, веха 6)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from jose import JWTError, jwt

from backend.src.domain.ports.token_service_port import (
    InvalidTokenError,
    RefreshTokenClaims,
    TokenServicePort,
)

_ACCESS_TYPE = "access"
_REFRESH_TYPE = "refresh"


class JoseTokenService(TokenServicePort):
    """Access/refresh-токены HS256 через python-jose."""

    def __init__(
        self,
        secret: str,
        alg: str = "HS256",
        expire_minutes: int = 1440,
        refresh_expire_days: int = 30,
    ) -> None:
        self._secret = secret
        self._alg = alg
        self._expire_minutes = expire_minutes
        self._refresh_expire_days = refresh_expire_days

    def create_access_token(self, user_id: UUID) -> str:
        """Выпустить access-токен: sub, jti, iat, exp, type=access."""
        now = datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "jti": str(uuid4()),
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(minutes=self._expire_minutes)).timestamp()
            ),
            "type": _ACCESS_TYPE,
        }
        return jwt.encode(payload, self._secret, algorithm=self._alg)

    def decode_access_token(self, token: str) -> UUID:
        """Проверить подпись/срок/тип токена и вернуть ID пользователя."""
        payload = self._decode(token, expected_type=_ACCESS_TYPE)
        try:
            return UUID(str(payload["sub"]))
        except (KeyError, ValueError) as err:
            raise InvalidTokenError("Токен недействителен") from err

    def create_refresh_token(self, user_id: UUID) -> str:
        """Выпустить refresh-токен: sub, jti, iat, exp, type=refresh."""
        now = datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "jti": str(uuid4()),
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(days=self._refresh_expire_days)).timestamp()
            ),
            "type": _REFRESH_TYPE,
        }
        return jwt.encode(payload, self._secret, algorithm=self._alg)

    def decode_refresh_token(self, token: str) -> RefreshTokenClaims:
        """Проверить refresh-токен и вернуть (user_id, jti, expires_at)."""
        payload = self._decode(token, expected_type=_REFRESH_TYPE)
        try:
            user_id = UUID(str(payload["sub"]))
            jti = UUID(str(payload["jti"]))
            expires_at = datetime.fromtimestamp(int(payload["exp"]), UTC)
        except (KeyError, ValueError, TypeError) as err:
            raise InvalidTokenError("Токен недействителен") from err
        return RefreshTokenClaims(
            user_id=user_id,
            jti=jti,
            expires_at=expires_at,
        )

    def _decode(self, token: str, expected_type: str) -> dict:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._alg],
                options={"require_exp": True, "require_sub": True},
            )
        except JWTError as err:
            raise InvalidTokenError("Токен недействителен") from err

        if payload.get("type") != expected_type:
            raise InvalidTokenError("Токен недействителен")
        return payload
