"""Сервисный токен gateway→backend (шаг 4.3, JWT HS256 со scope-клеймами).

Отдельный механизм от пользовательского JWT (`JoseTokenService`):
- пользовательский токен даёт права пользователя, сервисный — только scope агента;
- ошибки — доменные (`InvalidGatewayTokenError`), HTTP-коды выставляет слой API.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt

_ALG = "HS256"
_DEFAULT_SUBJECT = "gip-mcp-gateway"


class InvalidGatewayTokenError(Exception):
    """Сервисный токен недействителен (подпись, срок, отсутствие sub/секрета)."""


@dataclass(frozen=True)
class GatewayPrincipal:
    """Разобранный сервисный токен: субъект и его scopes."""

    sub: str
    scopes: frozenset[str]


def issue_gateway_token(
    secret: str,
    scopes: list[str],
    ttl_days: int = 90,
    subject: str = _DEFAULT_SUBJECT,
) -> str:
    """Выпустить сервисный токен: sub, scope (list), iat, exp.

    Raises:
        InvalidGatewayTokenError: секрет не задан.
    """
    if not secret:
        raise InvalidGatewayTokenError(
            "GATEWAY_TOKEN_SECRET не задан: выпуск токена невозможен"
        )

    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "scope": list(scopes),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=ttl_days)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=_ALG)


def verify_gateway_token(token: str, secret: str) -> GatewayPrincipal:
    """Проверить подпись/срок сервисного токена и вернуть principal.

    Raises:
        InvalidGatewayTokenError: пустой секрет, битая подпись, истёкший срок,
            отсутствующий `sub`.
    """
    if not secret:
        raise InvalidGatewayTokenError(
            "GATEWAY_TOKEN_SECRET не задан: сервисная поверхность выключена"
        )

    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[_ALG],
            options={"require_exp": True, "require_sub": True},
        )
    except JWTError as err:
        raise InvalidGatewayTokenError(
            "Сервисный токен недействителен"
        ) from err

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise InvalidGatewayTokenError("Сервисный токен недействителен")

    return GatewayPrincipal(
        sub=sub,
        scopes=_normalize_scope(payload.get("scope")),
    )


def _normalize_scope(raw: object) -> frozenset[str]:
    """Привести `scope` (строка, разделённая пробелами, либо список) к frozenset."""
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        return frozenset(part for part in raw.split() if part)
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(str(part) for part in raw if part)
    return frozenset()
