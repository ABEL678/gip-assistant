"""JWT-реализация TokenServicePort (python-jose, Auth-каркас, веха 6)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from jose import JWTError, jwt

from backend.src.domain.ports.token_service_port import (
    InvalidTokenError,
    TokenServicePort,
)

_TOKEN_TYPE = "access"


class JoseTokenService(TokenServicePort):
    """Access-токены HS256 через python-jose."""

    def __init__(
        self,
        secret: str,
        alg: str = "HS256",
        expire_minutes: int = 1440,
    ) -> None:
        self._secret = secret
        self._alg = alg
        self._expire_minutes = expire_minutes

    def create_access_token(self, user_id: UUID) -> str:
        """Выпустить access-токен: sub=user_id, iat, exp, type=access."""
        now = datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(minutes=self._expire_minutes)).timestamp()
            ),
            "type": _TOKEN_TYPE,
        }
        return jwt.encode(payload, self._secret, algorithm=self._alg)

    def decode_access_token(self, token: str) -> UUID:
        """Проверить подпись/срок/тип токена и вернуть ID пользователя."""
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._alg],
                options={"require_exp": True, "require_sub": True},
            )
        except JWTError as err:
            raise InvalidTokenError("Токен недействителен") from err

        if payload.get("type") != _TOKEN_TYPE:
            raise InvalidTokenError("Токен недействителен")

        try:
            return UUID(str(payload["sub"]))
        except (KeyError, ValueError) as err:
            raise InvalidTokenError("Токен недействителен") from err
