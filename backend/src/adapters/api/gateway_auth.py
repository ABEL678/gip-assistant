"""Аутентификация/авторизация контура MCP и приём durable-журнала (G-B03/G-B04).

Проверки на каждый запрос (без кэша между запросами):
- service-токен gateway→backend: подпись, issuer, audience, срок, jti в реестре
  `gateway_service_tokens`, отзыв, scope;
- agent-токен субъекта (заголовок `X-Agent-Token`): подпись, issuer, audience,
  срок, jti в реестре `mcp_agent_tokens`, отзыв токена/субъекта, совпадение
  клеймов с актуальной записью субъекта;
- проект: запрошенный `project_id` обязан совпадать с привязанным к субъекту;
- профиль `agent_rfi`, требуемый scope, организация проекта;
- владелец активен, фактически состоит в проекте; для мутаций глобальная роль
  допускает CREATE и членство не `observer`.

Только после этих проверок роут вызывает бизнес-сервис. Отказы — до сервиса.
"""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.src.adapters.api.dependencies import (
    DbSession,
    SettingsDep,
    get_project_member_repo,
    get_project_repo,
    get_user_repo,
)
from backend.src.adapters.db.repositories.mcp_security_repository import (
    SqlAlchemyGatewayServiceTokenRepository,
    SqlAlchemyMcpAgentTokenRepository,
    SqlAlchemyMcpServiceSubjectRepository,
    SqlAlchemyToolCallLogRepository,
)
from backend.src.adapters.security.gateway_token import (
    DEFAULT_AGENT_AUDIENCE,
    DEFAULT_ISSUER,
    DEFAULT_SERVICE_AUDIENCE,
    GatewayPrincipal,
    InvalidGatewayTokenError,
    verify_agent_token,
    verify_service_token,
)
from backend.src.domain.entities.mcp_security import McpServiceSubject
from backend.src.domain.ports.mcp_security import (
    GatewayServiceTokenRepository,
    McpAgentTokenRepository,
    McpServiceSubjectRepository,
    ToolCallLogRepository,
)
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectRepository,
    UserRepository,
)
from backend.src.domain.services.permission_service import PermissionService
from backend.src.domain.services.project_access import (
    can_access_project,
    same_organization,
)
from backend.src.domain.value_objects.enums import ProjectMemberRole
from backend.src.domain.value_objects.mcp_security import McpSubjectStatus
from backend.src.domain.value_objects.permissions import Operation

ALLOWED_PROFILE = "agent_rfi"
PROJECT_NOT_FOUND_DETAIL = "Объект не найден"
_PERMISSIONS = PermissionService()
_bearer_scheme = HTTPBearer(auto_error=False)


# ---------- Repository providers (override в тестах) ----------


def get_mcp_subject_repo(session: DbSession) -> McpServiceSubjectRepository:
    return SqlAlchemyMcpServiceSubjectRepository(session)


def get_mcp_agent_token_repo(session: DbSession) -> McpAgentTokenRepository:
    return SqlAlchemyMcpAgentTokenRepository(session)


def get_gateway_service_token_repo(
    session: DbSession,
) -> GatewayServiceTokenRepository:
    return SqlAlchemyGatewayServiceTokenRepository(session)


def get_tool_call_log_repo(session: DbSession) -> ToolCallLogRepository:
    return SqlAlchemyToolCallLogRepository(session)


McpSubjectRepoDep = Annotated[
    McpServiceSubjectRepository, Depends(get_mcp_subject_repo)
]
McpAgentTokenRepoDep = Annotated[
    McpAgentTokenRepository, Depends(get_mcp_agent_token_repo)
]
GatewayServiceTokenRepoDep = Annotated[
    GatewayServiceTokenRepository, Depends(get_gateway_service_token_repo)
]
ToolCallLogRepoDep = Annotated[
    ToolCallLogRepository, Depends(get_tool_call_log_repo)
]


# ---------- Service token (gateway→backend) ----------


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_gateway_service_principal(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    app_settings: SettingsDep,
    token_repo: GatewayServiceTokenRepoDep,
) -> GatewayPrincipal:
    """Проверить service-токен и его реестровую запись (отзыв/срок)."""
    if credentials is None:
        raise _unauthorized()
    try:
        claims = verify_service_token(
            credentials.credentials,
            app_settings.GATEWAY_TOKEN_SECRET,
            audience=getattr(
                app_settings, "GATEWAY_SERVICE_AUDIENCE", DEFAULT_SERVICE_AUDIENCE
            ),
            issuer=getattr(app_settings, "GATEWAY_TOKEN_ISSUER", DEFAULT_ISSUER),
        )
    except InvalidGatewayTokenError as err:
        raise _unauthorized() from err

    row = await token_repo.get_by_jti(claims.jti)
    if row is None or row.revoked_at is not None:
        raise _unauthorized()
    if row.expires_at <= datetime.now(UTC):
        raise _unauthorized()
    if row.subject != claims.sub:
        raise _unauthorized()
    if int(row.expires_at.timestamp()) != int(claims.exp.timestamp()):
        raise _unauthorized()
    return replace(claims, scopes=claims.scopes & frozenset(row.scopes))


GatewayServicePrincipalDep = Annotated[
    GatewayPrincipal, Depends(get_gateway_service_principal)
]


def require_gateway_service_scope(
    *required: str,
) -> Callable[[GatewayPrincipal], Awaitable[GatewayPrincipal]]:
    """Фабрика зависимости: service-токен обязан иметь все `required` scopes."""

    async def _dependency(
        principal: GatewayServicePrincipalDep,
    ) -> GatewayPrincipal:
        for scope in required:
            if scope not in principal.scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"scope required: {scope}",
                )
        return principal

    return _dependency


# ---------- Agent token (проектно-привязанный субъект) ----------


class GatewayAccessGuard:
    """Проверенный agent-контекст запроса; `authorize` — перед сервисом."""

    def __init__(
        self,
        *,
        principal: GatewayPrincipal,
        subject: McpServiceSubject,
        effective_scopes: frozenset[str],
        project_repo: ProjectRepository,
        user_repo: UserRepository,
        member_repo: ProjectMemberRepository,
    ) -> None:
        self.principal = principal
        self.subject = subject
        self.effective_scopes = effective_scopes
        self._project_repo = project_repo
        self._user_repo = user_repo
        self._member_repo = member_repo

    async def authorize(
        self,
        *,
        project_id: UUID | None,
        scope: str,
        operation: Operation,
    ) -> None:
        """Разрешить операцию в привязанном проекте или бросить 401/403/404."""
        if project_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="project_id required",
            )
        if project_id != self.subject.project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=PROJECT_NOT_FOUND_DETAIL,
            )
        if self.subject.profile != ALLOWED_PROFILE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="profile not allowed",
            )
        if scope not in self.effective_scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"scope required: {scope}",
            )

        project = await self._project_repo.get_by_id(self.subject.project_id)
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=PROJECT_NOT_FOUND_DETAIL,
            )
        # G-B07: организация субъекта и проекта обязана быть задана и
        # совпадать. `NULL` с любой стороны — отказ (раньше NULL == NULL
        # проходило как равенство — fail-open).
        if not same_organization(project, self.subject.organization_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="organization mismatch",
            )

        owner = await self._user_repo.get_by_id(self.subject.owner_user_id)
        if owner is None or not owner.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="owner inactive",
            )
        membership = await self._member_repo.get_by_project_and_user(
            project.id, owner.id
        )
        # G-B03 сохранён: сервисный субъект действует только за владельца,
        # который фактически состоит в проекте.
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="project membership required",
            )
        # G-B07: владелец проходит ту же политику организации, что и человек
        # в API (`can_access_project`): чужая организация / NULL → 403,
        # `ADMIN` — существующее глобальное исключение владельца.
        if not can_access_project(project, owner, membership):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="organization mismatch",
            )
        if not _PERMISSIONS.can(owner.role, operation):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="insufficient role",
            )
        if operation in {
            Operation.CREATE,
            Operation.UPDATE,
            Operation.DELETE,
        } and membership.role_in_project not in {
            ProjectMemberRole.GIP,
            ProjectMemberRole.GROUP_LEAD,
        }:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="project role cannot mutate",
            )


async def get_gateway_access_guard(
    _service: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope("gateway:proxy")),
    ],
    app_settings: SettingsDep,
    subject_repo: McpSubjectRepoDep,
    token_repo: McpAgentTokenRepoDep,
    project_repo: Annotated[ProjectRepository, Depends(get_project_repo)],
    user_repo: Annotated[UserRepository, Depends(get_user_repo)],
    member_repo: Annotated[
        ProjectMemberRepository, Depends(get_project_member_repo)
    ],
    agent_token: Annotated[str | None, Header(alias="X-Agent-Token")] = None,
) -> GatewayAccessGuard:
    """Проверить agent-токен, реестры, отзыв и вернуть guard запроса."""
    if not agent_token:
        raise _unauthorized()
    try:
        claims = verify_agent_token(
            agent_token,
            app_settings.GATEWAY_TOKEN_SECRET,
            audience=getattr(
                app_settings, "GATEWAY_AGENT_AUDIENCE", DEFAULT_AGENT_AUDIENCE
            ),
            issuer=getattr(app_settings, "GATEWAY_TOKEN_ISSUER", DEFAULT_ISSUER),
        )
    except InvalidGatewayTokenError as err:
        raise _unauthorized() from err

    subject_id = UUID(claims.sub)
    token_row = await token_repo.get_by_jti(claims.jti)
    if token_row is None or token_row.revoked_at is not None:
        raise _unauthorized()
    if token_row.subject_id != subject_id:
        raise _unauthorized()
    if token_row.expires_at <= datetime.now(UTC):
        raise _unauthorized()
    if int(token_row.expires_at.timestamp()) != int(claims.exp.timestamp()):
        raise _unauthorized()

    subject = await subject_repo.get_by_id(subject_id)
    if subject is None or subject.revoked_at is not None:
        raise _unauthorized()
    if subject.status != McpSubjectStatus.ACTIVE:
        raise _unauthorized()
    if (
        subject.project_id != claims.project_id
        or subject.organization_id != claims.organization_id
        or subject.owner_user_id != claims.owner_user_id
        or subject.profile != claims.profile
    ):
        raise _unauthorized()

    effective_scopes = claims.scopes & frozenset(subject.scopes)
    return GatewayAccessGuard(
        principal=claims,
        subject=subject,
        effective_scopes=effective_scopes,
        project_repo=project_repo,
        user_repo=user_repo,
        member_repo=member_repo,
    )


GatewayAccessGuardDep = Annotated[
    GatewayAccessGuard, Depends(get_gateway_access_guard)
]
