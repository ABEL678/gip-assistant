"""Управление MCP-субъектами и токенами (G-B03): выпуск, отзыв, реестры.

CLI работает с БД backend и печатает JWT в stdout; секрет читается из
окружения `GATEWAY_TOKEN_SECRET` (или настроек backend). Сам токен в логи
не пишется. Запуск из корня репозитория:

    $env:GATEWAY_TOKEN_SECRET = "<секрет>"
    .venv\\Scripts\\python.exe backend/scripts/manage_mcp_access.py issue-subject `
        --name rfi-agent-project-a --project-id <uuid> --owner-user-id <uuid>

    ... issue-token --subject rfi-agent-project-a
    ... revoke-subject --subject rfi-agent-project-a --reason rotation
    ... revoke-agent-token --jti <uuid>
    ... issue-service-token
    ... revoke-service-token --jti <uuid>

Субъект профиля `agent_rfi` привязан к проекту, организации проекта и
владельцу-человеку; членство владельца проверяется и при выпуске, и на
каждом запросе backend.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.src.adapters.db.repositories.mcp_security_repository import (  # noqa: E402
    SqlAlchemyGatewayServiceTokenRepository,
    SqlAlchemyMcpAgentTokenRepository,
    SqlAlchemyMcpServiceSubjectRepository,
)
from backend.src.adapters.db.repositories.project_member_repo import (  # noqa: E402
    SqlAlchemyProjectMemberRepository,
)
from backend.src.adapters.db.repositories.project_repo import (  # noqa: E402
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.user_repo import (  # noqa: E402
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal  # noqa: E402
from backend.src.adapters.security.gateway_token import (  # noqa: E402
    ALLOWED_AGENT_SCOPES,
    DEFAULT_AGENT_SCOPES,
    DEFAULT_SERVICE_SCOPES,
    InvalidGatewayTokenError,
    issue_agent_token,
    issue_service_token,
)
from backend.src.config import get_settings  # noqa: E402
from backend.src.domain.entities.mcp_security import (  # noqa: E402
    GatewayServiceToken,
    McpAgentToken,
    McpServiceSubject,
)
from backend.src.domain.services.permission_service import (  # noqa: E402
    PermissionService,
)
from backend.src.domain.value_objects.enums import (  # noqa: E402
    ProjectMemberRole,
)
from backend.src.domain.value_objects.mcp_security import (  # noqa: E402
    McpSubjectStatus,
)
from backend.src.domain.value_objects.permissions import Operation  # noqa: E402

#: Scope сервисных токенов gateway→backend. `agent-tools:*` — инструменты
#: GIP для агентов СОД (задачи 4.1–4.2): выпускаются отдельным токеном без
#: `gateway:proxy`, чтобы адаптер СОД не получал лишних прав MCP-контура.
ALLOWED_SERVICE_SCOPES = frozenset(
    {
        "gateway:proxy",
        "audit:write",
        "agent-tools:project:read",
        "agent-tools:tasks:read",
        "agent-tools:tasks:write",
        "agent-tools:rfi:read",
    }
)
DEFAULT_TTL_DAYS = 30
_PERMISSIONS = PermissionService()


class CliError(Exception):
    """Ошибка управления (сообщение без секретов)."""


def _parse_csv(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _secret_and_settings():
    settings = get_settings()
    secret = os.environ.get("GATEWAY_TOKEN_SECRET") or settings.GATEWAY_TOKEN_SECRET
    if not secret:
        raise CliError("GATEWAY_TOKEN_SECRET не задан")
    return secret, settings


def _ttl_seconds(days: int) -> int:
    if days <= 0:
        raise CliError("--ttl-days должен быть > 0")
    return days * 24 * 60 * 60


async def _find_subject(repo, ident: str) -> McpServiceSubject:
    try:
        subject = await repo.get_by_id(UUID(ident))
    except ValueError:
        subject = await repo.get_by_name(ident)
    if subject is None:
        raise CliError("субъект не найден")
    return subject


def _validate_agent_scopes(scopes: Sequence[str]) -> list[str]:
    normalized = sorted(set(scopes))
    if not normalized:
        raise CliError("список scope пуст")
    unknown = set(normalized) - ALLOWED_AGENT_SCOPES
    if unknown:
        raise CliError(
            "scope вне контура agent_rfi: " + ", ".join(sorted(unknown))
        )
    return normalized


def _ensure_owner_can_use(
    subject: McpServiceSubject, *, user, membership
) -> None:
    """Проверить, что владелец вправе использовать выданные scopes."""
    if not _PERMISSIONS.can(user.role, Operation.READ):
        raise CliError("роль владельца не допускает чтение")
    needs_write = bool({"rfi:write", "agentlog:write"} & set(subject.scopes))
    if needs_write:
        if not _PERMISSIONS.can(user.role, Operation.CREATE):
            raise CliError("роль владельца не допускает запись")
        if membership.role_in_project not in {
            ProjectMemberRole.GIP,
            ProjectMemberRole.GROUP_LEAD,
        }:
            raise CliError("членство владельца не допускает мутации")


async def _issue_subject_in_session(
    session, args, *, secret, settings
) -> str:
    project_id = args.project_id
    owner_id = args.owner_user_id
    if args.profile != "agent_rfi":
        raise CliError("в P0 разрешён только профиль agent_rfi")
    scopes = _validate_agent_scopes(_parse_csv(args.scopes))
    ttl = _ttl_seconds(args.ttl_days)

    project_repo = SqlAlchemyProjectRepository(session)
    user_repo = SqlAlchemyUserRepository(session)
    member_repo = SqlAlchemyProjectMemberRepository(session)
    subject_repo = SqlAlchemyMcpServiceSubjectRepository(session)
    token_repo = SqlAlchemyMcpAgentTokenRepository(session)

    if await subject_repo.get_by_name(args.name) is not None:
        raise CliError("субъект с таким именем уже существует")
    project = await project_repo.get_by_id(project_id)
    if project is None:
        raise CliError("проект не найден")
    owner = await user_repo.get_by_id(owner_id)
    if owner is None or not owner.is_active:
        raise CliError("владелец не найден или неактивен")
    membership = await member_repo.get_by_project_and_user(project_id, owner_id)
    if membership is None:
        raise CliError("у владельца нет членства в проекте")

    now = datetime.now(UTC)
    exp = now + timedelta(seconds=ttl)
    jti = uuid4()
    subject = McpServiceSubject(
        name=args.name,
        project_id=project.id,
        organization_id=project.organization_id,
        owner_user_id=owner.id,
        profile="agent_rfi",
        scopes=scopes,
        created_by_user_id=owner.id,
    )
    _ensure_owner_can_use(subject, user=owner, membership=membership)
    token = issue_agent_token(
        secret,
        subject_id=subject.id,
        project_id=subject.project_id,
        organization_id=subject.organization_id,
        owner_user_id=subject.owner_user_id,
        profile=subject.profile,
        scopes=subject.scopes,
        jti=jti,
        ttl_seconds=max(1, int((exp - now).total_seconds())),
        issuer=settings.GATEWAY_TOKEN_ISSUER,
        audience=settings.GATEWAY_AGENT_AUDIENCE,
        now=now,
    )
    await subject_repo.save(subject)
    await token_repo.add(
        McpAgentToken(
            jti=jti,
            subject_id=subject.id,
            expires_at=exp,
            issued_by_user_id=owner.id,
        )
    )
    return token


async def _issue_token_in_session(session, args, *, secret, settings) -> str:
    subject_repo = SqlAlchemyMcpServiceSubjectRepository(session)
    token_repo = SqlAlchemyMcpAgentTokenRepository(session)
    subject = await _find_subject(subject_repo, args.subject)
    if subject.status != McpSubjectStatus.ACTIVE or subject.revoked_at is not None:
        raise CliError("субъект отозван")
    ttl = _ttl_seconds(args.ttl_days)
    now = datetime.now(UTC)
    exp = now + timedelta(seconds=ttl)
    jti = uuid4()
    token = issue_agent_token(
        secret,
        subject_id=subject.id,
        project_id=subject.project_id,
        organization_id=subject.organization_id,
        owner_user_id=subject.owner_user_id,
        profile=subject.profile,
        scopes=subject.scopes,
        jti=jti,
        ttl_seconds=ttl,
        issuer=settings.GATEWAY_TOKEN_ISSUER,
        audience=settings.GATEWAY_AGENT_AUDIENCE,
        now=now,
    )
    await token_repo.add(
        McpAgentToken(jti=jti, subject_id=subject.id, expires_at=exp)
    )
    return token


async def _issue_service_token_in_session(session, args, *, secret, settings) -> str:
    scopes = sorted(set(_parse_csv(args.scopes)))
    if not scopes:
        raise CliError("список scope пуст")
    unknown = set(scopes) - ALLOWED_SERVICE_SCOPES
    if unknown:
        raise CliError("scope вне контура gateway: " + ", ".join(sorted(unknown)))
    ttl = _ttl_seconds(args.ttl_days)
    now = datetime.now(UTC)
    exp = now + timedelta(seconds=ttl)
    jti = uuid4()
    token = issue_service_token(
        secret,
        jti=jti,
        subject=args.subject,
        scopes=scopes,
        ttl_seconds=ttl,
        issuer=settings.GATEWAY_TOKEN_ISSUER,
        audience=settings.GATEWAY_SERVICE_AUDIENCE,
        now=now,
    )
    repo = SqlAlchemyGatewayServiceTokenRepository(session)
    await repo.add(
        GatewayServiceToken(
            jti=jti,
            subject=args.subject,
            scopes=scopes,
            expires_at=exp,
        )
    )
    return token


async def _revoke_subject_in_session(session, args) -> str:
    subject_repo = SqlAlchemyMcpServiceSubjectRepository(session)
    token_repo = SqlAlchemyMcpAgentTokenRepository(session)
    subject = await _find_subject(subject_repo, args.subject)
    subject.status = McpSubjectStatus.REVOKED
    subject.revoked_at = datetime.now(UTC)
    subject.revocation_reason = args.reason
    await subject_repo.save(subject)
    revoked = await token_repo.revoke_by_subject(subject.id)
    return f"revoked subject {subject.id}; tokens_revoked={revoked}"


async def _revoke_agent_token_in_session(session, args) -> str:
    revoked = await SqlAlchemyMcpAgentTokenRepository(session).revoke(args.jti)
    return f"revoked agent token {args.jti}: {revoked}"


async def _revoke_service_token_in_session(session, args) -> str:
    revoked = await SqlAlchemyGatewayServiceTokenRepository(session).revoke(args.jti)
    return f"revoked service token {args.jti}: {revoked}"


async def _run(args) -> str:
    secret, settings = _secret_and_settings()
    handlers = {
        "issue-subject": lambda s: _issue_subject_in_session(
            s, args, secret=secret, settings=settings
        ),
        "issue-token": lambda s: _issue_token_in_session(
            s, args, secret=secret, settings=settings
        ),
        "issue-service-token": lambda s: _issue_service_token_in_session(
            s, args, secret=secret, settings=settings
        ),
        "revoke-subject": _revoke_subject_in_session,
        "revoke-agent-token": _revoke_agent_token_in_session,
        "revoke-service-token": _revoke_service_token_in_session,
    }
    handler = handlers[args.command]
    async with AsyncSessionLocal() as session:
        async with session.begin():
            return await handler(session)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Управление MCP-субъектами и токенами (G-B03)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("issue-subject", help="создать субъект и выпустить токен")
    p.add_argument("--name", required=True)
    p.add_argument("--project-id", required=True, type=UUID)
    p.add_argument("--owner-user-id", required=True, type=UUID)
    p.add_argument("--profile", default="agent_rfi")
    p.add_argument("--scopes", default=",".join(DEFAULT_AGENT_SCOPES))
    p.add_argument("--ttl-days", type=int, default=DEFAULT_TTL_DAYS)

    p = sub.add_parser("issue-token", help="выпустить ещё один токен субъекта")
    p.add_argument("--subject", required=True)
    p.add_argument("--ttl-days", type=int, default=DEFAULT_TTL_DAYS)

    p = sub.add_parser("revoke-subject", help="отозвать субъект и все его токены")
    p.add_argument("--subject", required=True)
    p.add_argument("--reason", default=None)

    p = sub.add_parser("revoke-agent-token", help="отозвать agent-токен по jti")
    p.add_argument("--jti", required=True, type=UUID)

    p = sub.add_parser("issue-service-token", help="выпустить service-токен gateway")
    p.add_argument("--subject", default="gip-mcp-gateway")
    p.add_argument("--scopes", default=",".join(DEFAULT_SERVICE_SCOPES))
    p.add_argument("--ttl-days", type=int, default=DEFAULT_TTL_DAYS)

    p = sub.add_parser("revoke-service-token", help="отозвать service-токен по jti")
    p.add_argument("--jti", required=True, type=UUID)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = asyncio.run(_run(args))
    except (CliError, InvalidGatewayTokenError) as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
