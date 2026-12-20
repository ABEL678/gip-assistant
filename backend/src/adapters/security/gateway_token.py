"""Сервисный токен gateway→backend (шаг 4.3, JWT HS256 со scope-клеймами).

Отдельный механизм от пользовательского JWT (`JoseTokenService`):
- пользовательский токен даёт права пользователя, сервисный — только scope
  агента и перечень проектов-периметра;
- ошибки — доменные (`InvalidGatewayTokenError`), HTTP-коды выставляет слой API.

Периметр проекта (R2, долг 4.3(а)): клейм `projects` — список UUID проектов,
к которым сервисному токену разрешено обращаться. Токен без клейма (старый
выпуск) прав на проектные операции не имеет: `projects` пуст, и проверка
`ensure_gateway_project` в слое API отдаёт 403 (fail-closed, а не «все
проекты»). Клейм с не-UUID/не-списком — недействительный токен (401).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from jose import JWTError, jwt

_ALG = "HS256"
_DEFAULT_SUBJECT = "gip-mcp-gateway"
_INVALID_TOKEN_MESSAGE = "Сервисный токен недействителен"


class InvalidGatewayTokenError(Exception):
    """Сервисный токен недействителен (подпись, срок, sub/секрет/клейм projects)."""


@dataclass(frozen=True)
class GatewayPrincipal:
    """Разобранный сервисный токен: субъект, scopes и проекты-периметр."""

    sub: str
    scopes: frozenset[str]
    #: UUID проектов из клейма `projects`; пусто — прав на проектные операции нет.
    projects: frozenset[UUID] = field(default_factory=frozenset)


def issue_gateway_token(
    secret: str,
    scopes: list[str],
    ttl_days: int = 90,
    subject: str = _DEFAULT_SUBJECT,
    projects: Iterable[UUID | str] | None = None,
) -> str:
    """Выпустить сервисный токен: sub, scope, projects, iat, exp.

    Args:
        projects: перечень UUID проектов-периметра (клейм `projects`).
            `None` — клейм не добавляется (старый формат); такой токен
            проходит аутентификацию, но проектные операции получают 403.
            Значения нормализуются к каноничным строкам UUID и сортируются.

    Raises:
        InvalidGatewayTokenError: секрет не задан или проект не UUID.
    """
    if not secret:
        raise InvalidGatewayTokenError(
            "GATEWAY_TOKEN_SECRET не задан: выпуск токена невозможен"
        )

    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": subject,
        "scope": list(scopes),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=ttl_days)).timestamp()),
    }
    if projects is not None:
        payload["projects"] = _projects_for_issue(projects)
    return jwt.encode(payload, secret, algorithm=_ALG)


def verify_gateway_token(token: str, secret: str) -> GatewayPrincipal:
    """Проверить подпись/срок сервисного токена и вернуть principal.

    Raises:
        InvalidGatewayTokenError: пустой секрет, битая подпись, истёкший срок,
            отсутствующий `sub`, клейм `projects` не список UUID.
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
        raise InvalidGatewayTokenError(_INVALID_TOKEN_MESSAGE) from err

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise InvalidGatewayTokenError(_INVALID_TOKEN_MESSAGE)

    return GatewayPrincipal(
        sub=sub,
        scopes=_normalize_scope(payload.get("scope")),
        projects=_normalize_projects_claim(payload.get("projects")),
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


def _parse_project_id(value: object) -> UUID:
    """UUID из клейма/аргумента выпуска; иначе — недействительный токен."""
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        raise InvalidGatewayTokenError(_INVALID_TOKEN_MESSAGE)
    try:
        return UUID(value)
    except (ValueError, AttributeError) as err:
        raise InvalidGatewayTokenError(_INVALID_TOKEN_MESSAGE) from err


def _projects_for_issue(projects: Iterable[UUID | str]) -> list[str]:
    """Каноничные строки UUID, без дублей, детерминированный порядок."""
    return sorted({str(_parse_project_id(item)) for item in projects})


def _normalize_projects_claim(raw: object) -> frozenset[UUID]:
    """Клейм `projects`: отсутствует → пусто (fail-closed), не список → ошибка."""
    if raw is None:
        return frozenset()
    if not isinstance(raw, (list, tuple)):
        raise InvalidGatewayTokenError(_INVALID_TOKEN_MESSAGE)
    return frozenset(_parse_project_id(item) for item in raw)
