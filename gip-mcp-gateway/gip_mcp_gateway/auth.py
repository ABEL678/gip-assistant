"""Проверка подписанных agent-токенов и контекст текущего запроса (G-B03).

Gateway проверяет подпись/issuer/audience/срок/клеймы локально. Отзыв и
фактическое членство — authority backend: шлюз не подключается к БД, а
передаёт исходный agent-токен в `X-Agent-Token` на каждый вызов backend.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from jose import JWTError, jwt

ALG = "HS256"
TOKEN_USE_AGENT = "agent"


class InvalidAgentTokenError(Exception):
    """Agent-токен недействителен (подпись/срок/issuer/audience/клеймы)."""


@dataclass(frozen=True)
class AgentPrincipal:
    """Проверенные клеймы agent-токена."""

    subject_id: UUID
    jti: UUID
    project_id: UUID
    organization_id: UUID | None
    owner_user_id: UUID
    profile: str
    scopes: frozenset[str]
    exp: datetime
    issuer: str
    audience: str


@dataclass(frozen=True)
class AgentContext:
    """Principal + исходный Bearer для проброса в backend (не логируется)."""

    principal: AgentPrincipal
    raw_token: str = field(repr=False)


_current_agent: ContextVar[AgentContext | None] = ContextVar(
    "gip_mcp_current_agent", default=None
)


def current_agent() -> AgentContext | None:
    """Текущий проверенный agent-контекст (None вне HTTP-запроса/в тестах)."""
    return _current_agent.get()


@contextmanager
def bind_agent(principal: AgentPrincipal, raw_token: str):
    """Привязать agent-контекст к текущей задаче (middleware и тесты)."""
    token = _current_agent.set(AgentContext(principal, raw_token))
    try:
        yield
    finally:
        _current_agent.reset(token)


def verify_agent_token(
    token: str,
    secret: str,
    *,
    issuer: str,
    audience: str,
) -> AgentPrincipal:
    """Проверить HS256 agent-токен; при любой ошибке — InvalidAgentTokenError."""
    if not secret:
        raise InvalidAgentTokenError("agent-токены не настроены")
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[ALG],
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
        raise InvalidAgentTokenError("agent-токен недействителен") from err

    if payload.get("token_use") != TOKEN_USE_AGENT:
        raise InvalidAgentTokenError("agent-токен недействителен")
    try:
        exp = datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
        principal = AgentPrincipal(
            subject_id=_uuid(payload, "sub"),
            jti=_uuid(payload, "jti"),
            project_id=_uuid(payload, "project_id"),
            organization_id=_optional_uuid(payload, "organization_id"),
            owner_user_id=_uuid(payload, "owner_user_id"),
            profile=_profile(payload),
            scopes=_normalize_scope(payload.get("scope")),
            exp=exp,
            issuer=str(payload["iss"]),
            audience=str(payload["aud"]),
        )
    except (KeyError, TypeError, ValueError, OverflowError) as err:
        raise InvalidAgentTokenError("agent-токен недействителен") from err
    return principal


def _uuid(payload: dict, name: str) -> UUID:
    return UUID(str(payload.get(name)))


def _optional_uuid(payload: dict, name: str) -> UUID | None:
    value = payload.get(name)
    if value is None or value == "":
        return None
    return UUID(str(value))


def _profile(payload: dict) -> str:
    profile = payload.get("profile")
    if not isinstance(profile, str) or not profile.strip():
        raise ValueError("profile")
    return profile


def _normalize_scope(raw: object) -> frozenset[str]:
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        return frozenset(part for part in raw.split() if part)
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(str(part) for part in raw if part)
    return frozenset()
