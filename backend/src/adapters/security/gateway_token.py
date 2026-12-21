"""Подписанные сервисные токены контура MCP (G-B03, JWT HS256).

Два разных назначения токена различаются клеймом `token_use` и audience:
- `agent` — проектно-привязанный субъект (`aud=gip-mcp-gateway`), его
  проверяют gateway (на /mcp) и backend (forwarded assertion в X-Agent-Token);
- `service` — транспортная идентичность gateway→backend (`aud=gip-backend`),
  только для проксирования и приёма журнала, без данных проекта.

Модуль проверяет только подпись/issuer/audience/срок/клеймы. Статус
отзыва, срок в реестре БД и членство владельца проверяет API-слой
(`adapters/api/gateway_auth.py`) на каждый запрос.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from jose import JWTError, jwt

_ALG = "HS256"
TOKEN_USE_AGENT = "agent"
TOKEN_USE_SERVICE = "service"
DEFAULT_SUBJECT = "gip-mcp-gateway"
DEFAULT_ISSUER = "gip-assistant"
DEFAULT_AGENT_AUDIENCE = "gip-mcp-gateway"
DEFAULT_SERVICE_AUDIENCE = "gip-backend"
DEFAULT_AGENT_SCOPES: tuple[str, ...] = (
    "rfi:read",
    "rfi:write",
    "agentlog:read",
    "agentlog:write",
)
ALLOWED_AGENT_SCOPES: frozenset[str] = frozenset(DEFAULT_AGENT_SCOPES)
DEFAULT_SERVICE_SCOPES: tuple[str, ...] = ("gateway:proxy", "audit:write")


class InvalidGatewayTokenError(Exception):
    """Токен недействителен (подпись, срок, issuer/audience, клеймы)."""


@dataclass(frozen=True)
class GatewayPrincipal:
    """Разобранные и проверенные клеймы токена."""

    sub: str
    scopes: frozenset[str]
    jti: UUID
    token_use: str
    exp: datetime
    issuer: str
    audience: str
    project_id: UUID | None = None
    organization_id: UUID | None = None
    owner_user_id: UUID | None = None
    profile: str | None = None


def issue_agent_token(
    secret: str,
    *,
    subject_id: UUID,
    project_id: UUID,
    organization_id: UUID | None,
    owner_user_id: UUID,
    profile: str,
    scopes: list[str] | tuple[str, ...],
    jti: UUID | None = None,
    ttl_seconds: int = 30 * 24 * 60 * 60,
    issuer: str = DEFAULT_ISSUER,
    audience: str = DEFAULT_AGENT_AUDIENCE,
    now: datetime | None = None,
) -> str:
    """Выпустить подписанный agent-токен проектно-привязанного субъекта."""
    if ttl_seconds <= 0:
        raise InvalidGatewayTokenError("ttl_seconds должен быть > 0")
    if not profile:
        raise InvalidGatewayTokenError("profile обязателен")
    now_dt = now or datetime.now(UTC)
    exp_dt = now_dt + timedelta(seconds=ttl_seconds)
    payload = {
        "token_use": TOKEN_USE_AGENT,
        "iss": issuer,
        "aud": audience,
        "sub": str(subject_id),
        "jti": str(jti or uuid4()),
        "iat": int(now_dt.timestamp()),
        "exp": int(exp_dt.timestamp()),
        "project_id": str(project_id),
        "organization_id": (
            str(organization_id) if organization_id is not None else None
        ),
        "owner_user_id": str(owner_user_id),
        "profile": profile,
        "scope": list(scopes),
    }
    return _encode(secret, payload)


def issue_service_token(
    secret: str,
    *,
    jti: UUID | None = None,
    subject: str = DEFAULT_SUBJECT,
    scopes: list[str] | tuple[str, ...] = DEFAULT_SERVICE_SCOPES,
    ttl_seconds: int = 30 * 24 * 60 * 60,
    issuer: str = DEFAULT_ISSUER,
    audience: str = DEFAULT_SERVICE_AUDIENCE,
    now: datetime | None = None,
) -> str:
    """Выпустить подписанный служебный токен gateway→backend."""
    if ttl_seconds <= 0:
        raise InvalidGatewayTokenError("ttl_seconds должен быть > 0")
    if not subject.strip():
        raise InvalidGatewayTokenError("sub обязателен")
    now_dt = now or datetime.now(UTC)
    exp_dt = now_dt + timedelta(seconds=ttl_seconds)
    payload = {
        "token_use": TOKEN_USE_SERVICE,
        "iss": issuer,
        "aud": audience,
        "sub": subject,
        "jti": str(jti or uuid4()),
        "iat": int(now_dt.timestamp()),
        "exp": int(exp_dt.timestamp()),
        "scope": list(scopes),
    }
    return _encode(secret, payload)


def verify_agent_token(
    token: str,
    secret: str,
    *,
    audience: str = DEFAULT_AGENT_AUDIENCE,
    issuer: str = DEFAULT_ISSUER,
) -> GatewayPrincipal:
    """Проверить подпись/issuer/audience/срок и наличие проектных клеймов."""
    payload = _decode(token, secret, audience, issuer, TOKEN_USE_AGENT)
    return GatewayPrincipal(
        sub=str(_uuid_claim(payload, "sub")),
        scopes=_normalize_scope(payload.get("scope")),
        jti=_uuid_claim(payload, "jti"),
        token_use=TOKEN_USE_AGENT,
        exp=_exp_claim(payload),
        issuer=str(payload["iss"]),
        audience=str(payload["aud"]),
        project_id=_uuid_claim(payload, "project_id"),
        organization_id=_optional_uuid_claim(payload, "organization_id"),
        owner_user_id=_uuid_claim(payload, "owner_user_id"),
        profile=_profile_claim(payload),
    )


def verify_service_token(
    token: str,
    secret: str,
    *,
    audience: str = DEFAULT_SERVICE_AUDIENCE,
    issuer: str = DEFAULT_ISSUER,
) -> GatewayPrincipal:
    """Проверить служебный токен gateway→backend."""
    payload = _decode(token, secret, audience, issuer, TOKEN_USE_SERVICE)
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise InvalidGatewayTokenError("Сервисный токен недействителен")
    return GatewayPrincipal(
        sub=sub,
        scopes=_normalize_scope(payload.get("scope")),
        jti=_uuid_claim(payload, "jti"),
        token_use=TOKEN_USE_SERVICE,
        exp=_exp_claim(payload),
        issuer=str(payload["iss"]),
        audience=str(payload["aud"]),
    )


# ---------- internal ----------


def _encode(secret: str, payload: dict) -> str:
    if not secret:
        raise InvalidGatewayTokenError(
            "GATEWAY_TOKEN_SECRET не задан: выпуск токена невозможен"
        )
    return jwt.encode(payload, secret, algorithm=_ALG)


def _decode(
    token: str,
    secret: str,
    audience: str,
    issuer: str,
    expected_use: str,
) -> dict:
    if not secret:
        raise InvalidGatewayTokenError(
            "GATEWAY_TOKEN_SECRET не задан: сервисная поверхность выключена"
        )
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[_ALG],
            audience=audience,
            issuer=issuer,
            options={
                "require_exp": True,
                "require_iat": True,
                "require_sub": True,
                "require_jti": True,
                "require_aud": True,
                "require_iss": True,
            },
        )
    except JWTError as err:
        raise InvalidGatewayTokenError("Токен недействителен") from err
    if payload.get("token_use") != expected_use:
        raise InvalidGatewayTokenError("Токен недействителен")
    return payload


def _uuid_claim(payload: dict, name: str) -> UUID:
    value = payload.get(name)
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError) as err:
        raise InvalidGatewayTokenError("Токен недействителен") from err


def _optional_uuid_claim(payload: dict, name: str) -> UUID | None:
    value = payload.get(name)
    if value is None or value == "":
        return None
    return _uuid_claim(payload, name)


def _exp_claim(payload: dict) -> datetime:
    try:
        return datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
    except (TypeError, ValueError, KeyError, OverflowError) as err:
        raise InvalidGatewayTokenError("Токен недействителен") from err


def _profile_claim(payload: dict) -> str:
    profile = payload.get("profile")
    if not isinstance(profile, str) or not profile.strip():
        raise InvalidGatewayTokenError("Токен недействителен")
    return profile


def _normalize_scope(raw: object) -> frozenset[str]:
    """Привести `scope` (строка через пробел либо список) к frozenset."""
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        return frozenset(part for part in raw.split() if part)
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(str(part) for part in raw if part)
    return frozenset()
