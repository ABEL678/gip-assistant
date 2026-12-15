"""FastAPI dependencies (DI через Depends).

Здесь мы связываем:
- SQLAlchemy-сессию (adapter/db)
- Репозитории (adapter/db/repositories)
- Доменные сервисы (domain/services)

И передаём их в роуты через `Depends`.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.repositories import (
    SqlAlchemyActionRepository,
    SqlAlchemyAgentLogRepository,
    SqlAlchemyBacklogItemRepository,
    SqlAlchemyBacklogItemRfiLinkRepository,
    SqlAlchemyChangeRepository,
    SqlAlchemyCorrectiveActionRepository,
    SqlAlchemyCrossTaskRepository,
    SqlAlchemyDecisionLinkRepository,
    SqlAlchemyDecisionNormRepository,
    SqlAlchemyDecisionRepository,
    SqlAlchemyDocumentLinkRepository,
    SqlAlchemyDocumentRepository,
    SqlAlchemyDocumentTypeRepository,
    SqlAlchemyDocumentVersionRepository,
    SqlAlchemyEmailVerificationRepository,
    SqlAlchemyEntityRepository,
    SqlAlchemyEntityTypeRepository,
    SqlAlchemyExternalIdLinkRepository,
    SqlAlchemyExternalStructureResolver,
    SqlAlchemyGoalRepository,
    SqlAlchemyImplementationPlanRepository,
    SqlAlchemyImportLogRepository,
    SqlAlchemyLLMSettingsRepository,
    SqlAlchemyManagementDecisionRepository,
    SqlAlchemyNormRepository,
    SqlAlchemyPremiseRepository,
    SqlAlchemyPresentationOutcomeRepository,
    SqlAlchemyProjectMemberRepository,
    SqlAlchemyProjectMemberSectionRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemyProjectSectionRepository,
    SqlAlchemyProjectStandardRepository,
    SqlAlchemyRaciAssignmentRepository,
    SqlAlchemyReleaseStageMilestoneRepository,
    SqlAlchemyReleaseStageRepository,
    SqlAlchemyResultRepository,
    SqlAlchemyRevisionDecisionRepository,
    SqlAlchemyRevisionRepository,
    SqlAlchemyRevokedTokenRepository,
    SqlAlchemyRfiRepository,
    SqlAlchemyRootCauseRepository,
    SqlAlchemySectionExecutorPlanRepository,
    SqlAlchemySpineAssignmentRepository,
    SqlAlchemySpineCallLogRepository,
    SqlAlchemySpineOutboxRepository,
    SqlAlchemyStageProgressRepository,
    SqlAlchemyStopFlagRepository,
    SqlAlchemyTaskRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.notifications.email_sender import SmtpEmailSender
from backend.src.adapters.security.argon2_password_hasher import (
    Argon2PasswordHasher,
)
from backend.src.adapters.security.fernet_cipher import FernetCipher
from backend.src.adapters.security.gateway_token import (
    GatewayPrincipal,
    InvalidGatewayTokenError,
    verify_gateway_token,
)
from backend.src.adapters.security.jose_token_service import JoseTokenService
from backend.src.bootstrap import get_container
from backend.src.config import Settings, get_settings, settings
from backend.src.domain.entities.user import User
from backend.src.domain.ports.email_port import EmailPort
from backend.src.domain.ports.external_structure_resolver import (
    ExternalStructureResolverPort,
)
from backend.src.domain.ports.goal_validator import GoalValidatorService
from backend.src.domain.ports.llm_provider import LLMProviderPort
from backend.src.domain.ports.password_hasher_port import PasswordHasherPort
from backend.src.domain.ports.repositories import (
    ActionRepository,
    AgentLogRepository,
    BacklogItemRepository,
    BacklogItemRfiLinkRepository,
    ChangeRepository,
    CorrectiveActionRepository,
    CrossTaskRepository,
    DecisionLinkRepository,
    DecisionNormRepository,
    DecisionRepository,
    DocumentLinkRepository,
    DocumentRepository,
    DocumentTypeRepository,
    DocumentVersionRepository,
    EmailVerificationRepository,
    EntityRepository,
    EntityTypeRepository,
    ExternalIdLinkRepository,
    GoalRepository,
    ImplementationPlanRepository,
    ImportLogRepository,
    LLMSettingsRepository,
    ManagementDecisionRepository,
    NormRepository,
    PremiseRepository,
    PresentationOutcomeRepository,
    ProjectMemberRepository,
    ProjectMemberSectionRepository,
    ProjectRepository,
    ProjectSectionRepository,
    ProjectStandardRepository,
    RaciAssignmentRepository,
    ReleaseStageMilestoneRepository,
    ReleaseStageRepository,
    ResultRepository,
    RevisionDecisionRepository,
    RevisionRepository,
    RevokedTokenRepository,
    RfiRepository,
    RootCauseRepository,
    SectionExecutorPlanRepository,
    SpineAssignmentRepository,
    SpineCallLogRepository,
    SpineOutboxRepository,
    StageProgressRepository,
    StopFlagRepository,
    TaskRepository,
    UserRepository,
)
from backend.src.domain.ports.secret_cipher import SecretCipherPort
from backend.src.domain.ports.spine_port import SpinePort
from backend.src.domain.ports.storage_port import StoragePort
from backend.src.domain.ports.token_service_port import (
    InvalidTokenError,
    TokenServicePort,
)
from backend.src.domain.services import (
    ActionService,
    AgentLogService,
    AuthService,
    BacklogItemRfiLinkService,
    BacklogItemService,
    ChangeService,
    CorrectiveActionService,
    CycleReviewService,
    DecisionLinkService,
    DecisionNormService,
    DecisionProposalService,
    DecisionService,
    DocumentLinkService,
    DocumentService,
    DocumentTypeService,
    DocumentVersionService,
    EmailVerificationService,
    EntityService,
    EntityTypeService,
    GoalProposalService,
    GoalService,
    ImportService,
    LLMSettingsService,
    ManagementDecisionService,
    MatrixService,
    NormService,
    PremiseService,
    PriorityMatrixService,
    ProjectMemberService,
    ProjectSectionService,
    ProjectService,
    ProjectStandardService,
    ProposalProtocolService,
    RaciService,
    ReleaseStageViewService,
    ResultService,
    RevisionDecisionService,
    RevisionService,
    RfiAgentService,
    RfiProposalService,
    RfiService,
    RootCauseService,
    RuleBasedGoalValidator,
    SectionExecutorPlanService,
    SimilarityMatrixService,
    SpineArtifactService,
    SpineAssignmentService,
    SpineCallService,
    SpineOutboxService,
    SpineSyncService,
    StopFlagService,
)
from backend.src.domain.value_objects.enums import UserRole

# ---------- Session ----------


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Открыть сессию БД на время запроса.

    После успешного запроса — commit.
    При ошибке — rollback.
    Сессия автоматически закроется (async with).
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


DbSession = Annotated[AsyncSession, Depends(get_db_session)]


# ---------- Repositories ----------


def get_project_repo(session: DbSession) -> ProjectRepository:
    return SqlAlchemyProjectRepository(session)


def get_project_member_repo(session: DbSession) -> ProjectMemberRepository:
    return SqlAlchemyProjectMemberRepository(session)


def get_project_section_repo(session: DbSession) -> ProjectSectionRepository:
    return SqlAlchemyProjectSectionRepository(session)


def get_project_member_section_repo(
    session: DbSession,
) -> ProjectMemberSectionRepository:
    return SqlAlchemyProjectMemberSectionRepository(session)


def get_task_repo(session: DbSession) -> TaskRepository:
    return SqlAlchemyTaskRepository(session)


def get_cross_task_repo(session: DbSession) -> CrossTaskRepository:
    return SqlAlchemyCrossTaskRepository(session)


def get_import_log_repo(session: DbSession) -> ImportLogRepository:
    return SqlAlchemyImportLogRepository(session)


def get_entity_type_repo(session: DbSession) -> EntityTypeRepository:
    return SqlAlchemyEntityTypeRepository(session)


def get_entity_repo(session: DbSession) -> EntityRepository:
    return SqlAlchemyEntityRepository(session)


def get_document_type_repo(session: DbSession) -> DocumentTypeRepository:
    return SqlAlchemyDocumentTypeRepository(session)


def get_document_repo(session: DbSession) -> DocumentRepository:
    return SqlAlchemyDocumentRepository(session)


def get_document_version_repo(session: DbSession) -> DocumentVersionRepository:
    return SqlAlchemyDocumentVersionRepository(session)


def get_document_link_repo(session: DbSession) -> DocumentLinkRepository:
    return SqlAlchemyDocumentLinkRepository(session)


def get_premise_repo(session: DbSession) -> PremiseRepository:
    return SqlAlchemyPremiseRepository(session)


def get_goal_repo(session: DbSession) -> GoalRepository:
    return SqlAlchemyGoalRepository(session)


def get_decision_repo(session: DbSession) -> DecisionRepository:
    return SqlAlchemyDecisionRepository(session)


def get_norm_repo(session: DbSession) -> NormRepository:
    return SqlAlchemyNormRepository(session)


def get_decision_link_repo(session: DbSession) -> DecisionLinkRepository:
    return SqlAlchemyDecisionLinkRepository(session)


def get_decision_norm_repo(session: DbSession) -> DecisionNormRepository:
    return SqlAlchemyDecisionNormRepository(session)


def get_result_repo(session: DbSession) -> ResultRepository:
    return SqlAlchemyResultRepository(session)


def get_project_standard_repo(session: DbSession) -> ProjectStandardRepository:
    return SqlAlchemyProjectStandardRepository(session)


def get_revision_repo(session: DbSession) -> RevisionRepository:
    return SqlAlchemyRevisionRepository(session)


def get_change_repo(session: DbSession) -> ChangeRepository:
    return SqlAlchemyChangeRepository(session)


def get_stop_flag_repo(session: DbSession) -> StopFlagRepository:
    return SqlAlchemyStopFlagRepository(session)


def get_revision_decision_repo(
    session: DbSession,
) -> RevisionDecisionRepository:
    return SqlAlchemyRevisionDecisionRepository(session)


def get_action_repo(session: DbSession) -> ActionRepository:
    return SqlAlchemyActionRepository(session)


def get_rfi_repo(session: DbSession) -> RfiRepository:
    return SqlAlchemyRfiRepository(session)


def get_user_repo(session: DbSession) -> UserRepository:
    return SqlAlchemyUserRepository(session)


def get_revoked_token_repo(session: DbSession) -> RevokedTokenRepository:
    return SqlAlchemyRevokedTokenRepository(session)


def get_llm_settings_repo(session: DbSession) -> LLMSettingsRepository:
    return SqlAlchemyLLMSettingsRepository(session)


def get_agent_log_repo(session: DbSession) -> AgentLogRepository:
    return SqlAlchemyAgentLogRepository(session)


ProjectRepoDep = Annotated[ProjectRepository, Depends(get_project_repo)]
ProjectMemberRepoDep = Annotated[
    ProjectMemberRepository, Depends(get_project_member_repo)
]
ProjectSectionRepoDep = Annotated[
    ProjectSectionRepository, Depends(get_project_section_repo)
]
ProjectMemberSectionRepoDep = Annotated[
    ProjectMemberSectionRepository, Depends(get_project_member_section_repo)
]
TaskRepoDep = Annotated[TaskRepository, Depends(get_task_repo)]
CrossTaskRepoDep = Annotated[CrossTaskRepository, Depends(get_cross_task_repo)]
ImportLogRepoDep = Annotated[ImportLogRepository, Depends(get_import_log_repo)]
EntityTypeRepoDep = Annotated[EntityTypeRepository, Depends(get_entity_type_repo)]
EntityRepoDep = Annotated[EntityRepository, Depends(get_entity_repo)]

DocumentTypeRepoDep = Annotated[DocumentTypeRepository, Depends(get_document_type_repo)]
DocumentRepoDep = Annotated[DocumentRepository, Depends(get_document_repo)]
DocumentVersionRepoDep = Annotated[DocumentVersionRepository, Depends(get_document_version_repo)]
DocumentLinkRepoDep = Annotated[DocumentLinkRepository, Depends(get_document_link_repo)]
PremiseRepoDep = Annotated[PremiseRepository, Depends(get_premise_repo)]
GoalRepoDep = Annotated[GoalRepository, Depends(get_goal_repo)]
DecisionRepoDep = Annotated[DecisionRepository, Depends(get_decision_repo)]
NormRepoDep = Annotated[NormRepository, Depends(get_norm_repo)]
DecisionLinkRepoDep = Annotated[DecisionLinkRepository, Depends(get_decision_link_repo)]
DecisionNormRepoDep = Annotated[DecisionNormRepository, Depends(get_decision_norm_repo)]
ResultRepoDep = Annotated[ResultRepository, Depends(get_result_repo)]
ProjectStandardRepoDep = Annotated[
    ProjectStandardRepository, Depends(get_project_standard_repo)
]
RevisionRepoDep = Annotated[RevisionRepository, Depends(get_revision_repo)]
ChangeRepoDep = Annotated[ChangeRepository, Depends(get_change_repo)]
StopFlagRepoDep = Annotated[StopFlagRepository, Depends(get_stop_flag_repo)]
RevisionDecisionRepoDep = Annotated[
    RevisionDecisionRepository, Depends(get_revision_decision_repo)
]
ActionRepoDep = Annotated[ActionRepository, Depends(get_action_repo)]
RfiRepoDep = Annotated[RfiRepository, Depends(get_rfi_repo)]
UserRepoDep = Annotated[UserRepository, Depends(get_user_repo)]
RevokedTokenRepoDep = Annotated[
    RevokedTokenRepository, Depends(get_revoked_token_repo)
]
AgentLogRepoDep = Annotated[AgentLogRepository, Depends(get_agent_log_repo)]


# ---------- LLM (M5, 6.14c-d) ----------


def get_secret_cipher() -> SecretCipherPort:
    """Fernet-шифрование ключей LLM (ключ — только из settings/.env)."""
    return FernetCipher(settings.LLM_ENCRYPTION_KEY)


def get_llm_provider() -> LLMProviderPort:
    """Активный LLM-провайдер из Composition Root (RuntimeLLMAdapter)."""
    return get_container().llm_provider


LLMSettingsRepoDep = Annotated[
    LLMSettingsRepository, Depends(get_llm_settings_repo)
]
SecretCipherDep = Annotated[SecretCipherPort, Depends(get_secret_cipher)]
LLMProviderDep = Annotated[LLMProviderPort, Depends(get_llm_provider)]


# ---------- Storage (M4) ----------


def get_storage_port() -> StoragePort:
    """Хранилище файлов, собранное в Composition Root (bootstrap)."""
    return get_container().storage_port


StoragePortDep = Annotated[StoragePort, Depends(get_storage_port)]


# ---------- Security (Auth-каркас, веха 6) ----------


def get_password_hasher() -> PasswordHasherPort:
    """Хэшер паролей (Argon2)."""
    return Argon2PasswordHasher()


def get_token_service() -> TokenServicePort:
    """Сервис JWT access-токенов (секрет и TTL — из settings)."""
    return JoseTokenService(
        secret=settings.JWT_SECRET,
        alg=settings.JWT_ALG,
        expire_minutes=settings.JWT_EXPIRE_MINUTES,
        refresh_expire_days=settings.JWT_REFRESH_EXPIRE_DAYS,
    )


PasswordHasherDep = Annotated[PasswordHasherPort, Depends(get_password_hasher)]
TokenServiceDep = Annotated[TokenServicePort, Depends(get_token_service)]

# auto_error=False: отсутствие заголовка → наш 401, а не 403 от HTTPBearer.
_bearer_scheme = HTTPBearer(auto_error=False)

_UNAUTHORIZED_DETAIL = "Требуется авторизация"


def _unauthorized() -> HTTPException:
    """401 без деталей: не раскрываем состояние токена/пользователя."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=_UNAUTHORIZED_DETAIL,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    user_repo: UserRepoDep,
    token_service: TokenServiceDep,
) -> User:
    """Пользователь по Bearer-токену. 401 — нет/невалидный токен, неактивен."""
    if credentials is None:
        raise _unauthorized()

    try:
        user_id = token_service.decode_access_token(credentials.credentials)
    except InvalidTokenError as err:
        raise _unauthorized() from err

    user = await user_repo.get_by_id(user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    return user


async def get_current_user_optional(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    user_repo: UserRepoDep,
    token_service: TokenServiceDep,
) -> User | None:
    """Пользователь по Bearer-токену или None (переходный период)."""
    if credentials is None:
        return None

    try:
        user_id = token_service.decode_access_token(credentials.credentials)
    except InvalidTokenError:
        return None

    user = await user_repo.get_by_id(user_id)
    if user is None or not user.is_active:
        return None
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]
OptionalCurrentUserDep = Annotated[
    User | None, Depends(get_current_user_optional)
]


async def require_admin(current_user: CurrentUserDep) -> User:
    """403, если пользователь не администратор.

    Пакет R1.1: привилегия определяется ролью `ADMIN`; флаг `users.is_admin`
    с шага R2.x не читается ни одной проверкой прав (остался полем модели и
    полем ответа `AuthUserRead`, где вычисляется из роли).
    """
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Требуется администратор",
        )
    return current_user


AdminUserDep = Annotated[User, Depends(require_admin)]


def get_auth_service(
    token_service: TokenServiceDep,
    revoked_repo: RevokedTokenRepoDep,
    user_repo: UserRepoDep,
) -> AuthService:
    """Сервис refresh/logout (шаг 6.1)."""
    return AuthService(
        token_service=token_service,
        revoked_repo=revoked_repo,
        user_repo=user_repo,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


# ---------- Email-подтверждение (задача 6.1a) ----------


def get_email_verification_repo(session: DbSession) -> EmailVerificationRepository:
    """Токены подтверждения email (таблица `email_verification_tokens`)."""
    return SqlAlchemyEmailVerificationRepository(session)


def get_email_sender() -> EmailPort:
    """SMTP-транспорт писем; пустой `SMTP_HOST` = транспорт выключен."""
    return SmtpEmailSender(
        host=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
        user=settings.SMTP_USER,
        password=settings.SMTP_PASSWORD,
        sender=settings.SMTP_FROM,
        use_tls=settings.SMTP_USE_TLS,
        timeout_seconds=settings.SMTP_TIMEOUT_SECONDS,
    )


EmailVerificationRepoDep = Annotated[
    EmailVerificationRepository, Depends(get_email_verification_repo)
]
EmailSenderDep = Annotated[EmailPort, Depends(get_email_sender)]


def get_email_verification_service(
    token_repo: EmailVerificationRepoDep,
    user_repo: UserRepoDep,
    email_port: EmailSenderDep,
) -> EmailVerificationService:
    """Выдача/погашение кодов подтверждения.

    Все правила — из settings: TTL кода, лимит попыток ввода, кулдаун
    повторной выдачи (M1), адрес страницы ввода кода в письме (M4), срок
    хранения протухших записей (S6), ключ HMAC для хеша кода.
    """
    return EmailVerificationService(
        token_repo=token_repo,
        user_repo=user_repo,
        email_port=email_port,
        ttl_hours=settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS,
        link_base_url=settings.APP_PUBLIC_BASE_URL,
        resend_cooldown_seconds=(
            settings.EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS
        ),
        retention_days=settings.EMAIL_VERIFICATION_TOKEN_RETENTION_DAYS,
        max_attempts=settings.EMAIL_VERIFICATION_MAX_ATTEMPTS,
        code_secret=settings.verification_code_secret,
    )


EmailVerificationServiceDep = Annotated[
    EmailVerificationService, Depends(get_email_verification_service)
]


# ---------- Security (сервисный токен gateway→backend, шаг 4.3) ----------


def get_app_settings() -> Settings:
    """Настройки приложения (singleton из .env)."""
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


async def get_gateway_principal(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    app_settings: SettingsDep,
) -> GatewayPrincipal:
    """Сервисный субъект gateway по Bearer-токену.

    401 — нет заголовка, битая подпись, истёкший срок или не задан секрет.
    Пользовательский JWT сюда не подходит: секреты разные.
    """
    if credentials is None:
        raise _unauthorized()

    try:
        return verify_gateway_token(
            credentials.credentials, app_settings.GATEWAY_TOKEN_SECRET
        )
    except InvalidGatewayTokenError as err:
        raise _unauthorized() from err


GatewayPrincipalDep = Annotated[
    GatewayPrincipal, Depends(get_gateway_principal)
]


def require_gateway_scope(
    *required: str,
) -> Callable[[GatewayPrincipal], Awaitable[GatewayPrincipal]]:
    """Фабрика зависимости: все `required` scope обязаны быть у principal.

    Токен валиден, но scope нет → 403 `detail="scope required: <scope>"`.
    """

    async def _dependency(
        principal: GatewayPrincipalDep,
    ) -> GatewayPrincipal:
        for scope in required:
            if scope not in principal.scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"scope required: {scope}",
                )
        return principal

    return _dependency


# ---------- Domain services ----------


def get_import_service(
    task_repo: TaskRepoDep,
    import_log_repo: ImportLogRepoDep,
) -> ImportService:
    return ImportService(
        task_repo=task_repo,
        import_log_repo=import_log_repo,
    )


def get_matrix_service(
    cross_task_repo: CrossTaskRepoDep,
    task_repo: TaskRepoDep,
) -> MatrixService:
    return MatrixService(
        cross_task_repo=cross_task_repo,
        task_repo=task_repo,
    )


def get_entity_type_service(
    entity_type_repo: EntityTypeRepoDep,
) -> EntityTypeService:
    return EntityTypeService(repo=entity_type_repo)


def get_entity_service(
    entity_repo: EntityRepoDep,
    entity_type_repo: EntityTypeRepoDep,
) -> EntityService:
    return EntityService(
        repo=entity_repo,
        entity_type_repo=entity_type_repo,
    )


def get_document_type_service(
    document_type_repo: DocumentTypeRepoDep,
) -> DocumentTypeService:
    return DocumentTypeService(repo=document_type_repo)


def get_document_service(
    document_repo: DocumentRepoDep,
    document_type_repo: DocumentTypeRepoDep,
    task_repo: TaskRepoDep,
    entity_repo: EntityRepoDep,
    action_repo: ActionRepoDep,
) -> DocumentService:
    return DocumentService(
        repo=document_repo,
        document_type_repo=document_type_repo,
        task_repo=task_repo,
        entity_repo=entity_repo,
        action_repo=action_repo,
    )


def get_document_version_service(
    version_repo: DocumentVersionRepoDep,
    document_repo: DocumentRepoDep,
    storage_port: StoragePortDep,
) -> DocumentVersionService:
    return DocumentVersionService(
        version_repo=version_repo,
        document_repo=document_repo,
        storage_port=storage_port,
    )


def get_document_link_service(
    document_link_repo: DocumentLinkRepoDep,
    document_repo: DocumentRepoDep,
) -> DocumentLinkService:
    return DocumentLinkService(
        repo=document_link_repo,
        document_repo=document_repo,
    )


def get_premise_service(
    premise_repo: PremiseRepoDep,
    goal_repo: GoalRepoDep,
    agent_log_repo: AgentLogRepoDep,
) -> PremiseService:
    return PremiseService(
        repo=premise_repo,
        goal_repo=goal_repo,
        agent_log_repo=agent_log_repo,
    )


def get_goal_service(
    goal_repo: GoalRepoDep,
    premise_repo: PremiseRepoDep,
) -> GoalService:
    return GoalService(repo=goal_repo, premise_repo=premise_repo)


def get_goal_proposal_service(
    premise_repo: PremiseRepoDep,
) -> GoalProposalService:
    return GoalProposalService(premise_repo=premise_repo)


def get_decision_service(
    decision_repo: DecisionRepoDep,
    project_repo: ProjectRepoDep,
    premise_repo: PremiseRepoDep,
    goal_repo: GoalRepoDep,
) -> DecisionService:
    return DecisionService(
        repo=decision_repo,
        project_repo=project_repo,
        premise_repo=premise_repo,
        goal_repo=goal_repo,
    )


def get_norm_service(
    norm_repo: NormRepoDep,
    document_repo: DocumentRepoDep,
) -> NormService:
    return NormService(repo=norm_repo, document_repo=document_repo)


def get_decision_link_service(
    link_repo: DecisionLinkRepoDep,
    decision_repo: DecisionRepoDep,
) -> DecisionLinkService:
    return DecisionLinkService(repo=link_repo, decision_repo=decision_repo)


def get_decision_norm_service(
    decision_norm_repo: DecisionNormRepoDep,
    decision_repo: DecisionRepoDep,
    norm_repo: NormRepoDep,
) -> DecisionNormService:
    return DecisionNormService(
        repo=decision_norm_repo,
        decision_repo=decision_repo,
        norm_repo=norm_repo,
    )


def get_decision_proposal_service(
    goal_repo: GoalRepoDep,
    decision_repo: DecisionRepoDep,
) -> DecisionProposalService:
    return DecisionProposalService(
        goal_repo=goal_repo,
        decision_repo=decision_repo,
    )


def get_goal_validator_service(
    goal_repo: GoalRepoDep,
    premise_repo: PremiseRepoDep,
    result_repo: ResultRepoDep,
    standard_repo: ProjectStandardRepoDep,
) -> RuleBasedGoalValidator:
    return RuleBasedGoalValidator(
        goal_repo=goal_repo,
        premise_repo=premise_repo,
        result_repo=result_repo,
        standard_repo=standard_repo,
    )


def get_similarity_matrix_service(
    premise_repo: PremiseRepoDep,
) -> SimilarityMatrixService:
    return SimilarityMatrixService(premise_repo=premise_repo)


def get_proposal_protocol_service(
    goal_repo: GoalRepoDep,
) -> ProposalProtocolService:
    return ProposalProtocolService(goal_repo=goal_repo)


def get_goal_validators(
    validator: "GoalValidatorServiceDep",
) -> list[GoalValidatorService]:
    """Список валидаторов для протокола. Сейчас — один, веха 6 — +LLM."""
    return [validator]


def get_result_service(
    result_repo: ResultRepoDep,
) -> ResultService:
    return ResultService(repo=result_repo)


def get_project_standard_service(
    standard_repo: ProjectStandardRepoDep,
    premise_repo: PremiseRepoDep,
) -> ProjectStandardService:
    return ProjectStandardService(
        repo=standard_repo, premise_repo=premise_repo
    )


def get_revision_service(
    revision_repo: RevisionRepoDep,
) -> RevisionService:
    return RevisionService(repo=revision_repo)


def get_action_service(
    action_repo: ActionRepoDep,
    task_repo: TaskRepoDep,
) -> ActionService:
    return ActionService(repo=action_repo, task_repo=task_repo)


def get_change_service(
    change_repo: ChangeRepoDep,
) -> ChangeService:
    return ChangeService(repo=change_repo)


def get_stop_flag_service(
    stop_flag_repo: StopFlagRepoDep,
) -> StopFlagService:
    return StopFlagService(repo=stop_flag_repo)


def get_revision_decision_service(
    decision_repo: RevisionDecisionRepoDep,
) -> RevisionDecisionService:
    return RevisionDecisionService(repo=decision_repo)


def get_rfi_service(
    rfi_repo: RfiRepoDep,
    task_repo: TaskRepoDep,
    project_repo: ProjectRepoDep,
    decision_repo: DecisionRepoDep,
    goal_repo: GoalRepoDep,
) -> RfiService:
    return RfiService(
        task_repo=task_repo,
        project_repo=project_repo,
        decision_repo=decision_repo,
        goal_repo=goal_repo,
        rfi_repo=rfi_repo,
    )


def get_rfi_proposal_service(
    decision_repo: DecisionRepoDep,
    rfi_repo: RfiRepoDep,
    goal_repo: GoalRepoDep,
) -> RfiProposalService:
    return RfiProposalService(
        decision_repo=decision_repo,
        rfi_repo=rfi_repo,
        goal_repo=goal_repo,
    )


def get_llm_settings_service(
    repo: LLMSettingsRepoDep,
    cipher: SecretCipherDep,
) -> LLMSettingsService:
    return LLMSettingsService(repo=repo, cipher=cipher)


def get_rfi_agent_service(
    rfi_service: "RfiServiceDep",
    agent_log_repo: AgentLogRepoDep,
) -> RfiAgentService:
    return RfiAgentService(
        rfi_service=rfi_service,
        log_repo=agent_log_repo,
    )


def get_agent_log_service(
    agent_log_repo: AgentLogRepoDep,
) -> AgentLogService:
    """Тонкий сервис записи в AgentLog (шаг 4.3, gateway tool notify)."""
    return AgentLogService(repository=agent_log_repo)


ImportServiceDep = Annotated[ImportService, Depends(get_import_service)]
MatrixServiceDep = Annotated[MatrixService, Depends(get_matrix_service)]
EntityTypeServiceDep = Annotated[EntityTypeService, Depends(get_entity_type_service)]
EntityServiceDep = Annotated[EntityService, Depends(get_entity_service)]

DocumentTypeServiceDep = Annotated[DocumentTypeService, Depends(get_document_type_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
DocumentVersionServiceDep = Annotated[DocumentVersionService, Depends(get_document_version_service)]
DocumentLinkServiceDep = Annotated[DocumentLinkService, Depends(get_document_link_service)]
PremiseServiceDep = Annotated[PremiseService, Depends(get_premise_service)]
GoalServiceDep = Annotated[GoalService, Depends(get_goal_service)]
GoalProposalServiceDep = Annotated[GoalProposalService, Depends(get_goal_proposal_service)]
DecisionServiceDep = Annotated[DecisionService, Depends(get_decision_service)]
NormServiceDep = Annotated[NormService, Depends(get_norm_service)]
DecisionLinkServiceDep = Annotated[
    DecisionLinkService, Depends(get_decision_link_service)
]
DecisionNormServiceDep = Annotated[
    DecisionNormService, Depends(get_decision_norm_service)
]
DecisionProposalServiceDep = Annotated[
    DecisionProposalService, Depends(get_decision_proposal_service)
]
GoalValidatorServiceDep = Annotated[RuleBasedGoalValidator, Depends(get_goal_validator_service)]
SimilarityMatrixServiceDep = Annotated[
    SimilarityMatrixService, Depends(get_similarity_matrix_service)
]
ProposalProtocolServiceDep = Annotated[
    ProposalProtocolService, Depends(get_proposal_protocol_service)
]
GoalValidatorsDep = Annotated[
    list[GoalValidatorService],
    Depends(get_goal_validators),
]
ResultServiceDep = Annotated[ResultService, Depends(get_result_service)]
ProjectStandardServiceDep = Annotated[
    ProjectStandardService, Depends(get_project_standard_service)
]
RevisionServiceDep = Annotated[RevisionService, Depends(get_revision_service)]
ChangeServiceDep = Annotated[ChangeService, Depends(get_change_service)]
StopFlagServiceDep = Annotated[StopFlagService, Depends(get_stop_flag_service)]
RevisionDecisionServiceDep = Annotated[
    RevisionDecisionService, Depends(get_revision_decision_service)
]
ActionServiceDep = Annotated[ActionService, Depends(get_action_service)]
RfiServiceDep = Annotated[RfiService, Depends(get_rfi_service)]
RfiProposalServiceDep = Annotated[RfiProposalService, Depends(get_rfi_proposal_service)]
LLMSettingsServiceDep = Annotated[
    LLMSettingsService, Depends(get_llm_settings_service)
]
RfiAgentServiceDep = Annotated[
    RfiAgentService, Depends(get_rfi_agent_service)
]
AgentLogServiceDep = Annotated[
    AgentLogService, Depends(get_agent_log_service)
]

# ---------- Спайн (шаг 5.2) ----------


def get_release_stage_repo(session: DbSession) -> ReleaseStageRepository:
    return SqlAlchemyReleaseStageRepository(session)


def get_release_stage_milestone_repo(
    session: DbSession,
) -> ReleaseStageMilestoneRepository:
    return SqlAlchemyReleaseStageMilestoneRepository(session)


def get_backlog_item_repo(session: DbSession) -> BacklogItemRepository:
    return SqlAlchemyBacklogItemRepository(session)


def get_external_id_link_repo(session: DbSession) -> ExternalIdLinkRepository:
    return SqlAlchemyExternalIdLinkRepository(session)


def get_spine_call_log_repo(session: DbSession) -> SpineCallLogRepository:
    return SqlAlchemySpineCallLogRepository(session)


def get_management_decision_repo(
    session: DbSession,
) -> ManagementDecisionRepository:
    return SqlAlchemyManagementDecisionRepository(session)


def get_implementation_plan_repo(
    session: DbSession,
) -> ImplementationPlanRepository:
    return SqlAlchemyImplementationPlanRepository(session)


def get_spine_outbox_repo(session: DbSession) -> SpineOutboxRepository:
    return SqlAlchemySpineOutboxRepository(session)


def get_stage_progress_repo(session: DbSession) -> StageProgressRepository:
    """Снимки фактов К3/К4 (шаг 5.3, append-only)."""
    return SqlAlchemyStageProgressRepository(session)


def get_presentation_outcome_repo(
    session: DbSession,
) -> PresentationOutcomeRepository:
    """Протоколы предъявления К5 (шаг 5.3, append-only)."""
    return SqlAlchemyPresentationOutcomeRepository(session)


def get_backlog_item_rfi_link_repo(
    session: DbSession,
) -> BacklogItemRfiLinkRepository:
    """SLA-зависимости «элемент состава ↔ RFI» (шаг 5.3)."""
    return SqlAlchemyBacklogItemRfiLinkRepository(session)


def get_external_structure_resolver(
    session: DbSession,
) -> ExternalStructureResolverPort:
    return SqlAlchemyExternalStructureResolver(session)


def get_spine_port() -> SpinePort:
    """Транспорт спайна из Composition Root (синглтон, без сессии)."""
    return get_container().spine_port


ReleaseStageRepoDep = Annotated[
    ReleaseStageRepository, Depends(get_release_stage_repo)
]
ReleaseStageMilestoneRepoDep = Annotated[
    ReleaseStageMilestoneRepository, Depends(get_release_stage_milestone_repo)
]
BacklogItemRepoDep = Annotated[
    BacklogItemRepository, Depends(get_backlog_item_repo)
]
ExternalIdLinkRepoDep = Annotated[
    ExternalIdLinkRepository, Depends(get_external_id_link_repo)
]
SpineCallLogRepoDep = Annotated[
    SpineCallLogRepository, Depends(get_spine_call_log_repo)
]
ManagementDecisionRepoDep = Annotated[
    ManagementDecisionRepository, Depends(get_management_decision_repo)
]
ImplementationPlanRepoDep = Annotated[
    ImplementationPlanRepository, Depends(get_implementation_plan_repo)
]
SpineOutboxRepoDep = Annotated[
    SpineOutboxRepository, Depends(get_spine_outbox_repo)
]
StageProgressRepoDep = Annotated[
    StageProgressRepository, Depends(get_stage_progress_repo)
]
PresentationOutcomeRepoDep = Annotated[
    PresentationOutcomeRepository, Depends(get_presentation_outcome_repo)
]
BacklogItemRfiLinkRepoDep = Annotated[
    BacklogItemRfiLinkRepository, Depends(get_backlog_item_rfi_link_repo)
]
ExternalStructureResolverDep = Annotated[
    ExternalStructureResolverPort, Depends(get_external_structure_resolver)
]
SpinePortDep = Annotated[SpinePort, Depends(get_spine_port)]


def get_spine_call_service(
    log_repo: SpineCallLogRepoDep,
    spine_port: SpinePortDep,
) -> SpineCallService:
    """Журналирование вызовов — на запрос (репозиторий запросной сессии)."""
    return SpineCallService(port=spine_port, log_repo=log_repo)


SpineCallServiceDep = Annotated[
    SpineCallService, Depends(get_spine_call_service)
]


def get_spine_outbox_service(
    outbox_repo: SpineOutboxRepoDep,
    link_repo: ExternalIdLinkRepoDep,
    decision_repo: ManagementDecisionRepoDep,
    plan_repo: ImplementationPlanRepoDep,
    call_service: SpineCallServiceDep,
) -> SpineOutboxService:
    return SpineOutboxService(
        outbox_repo=outbox_repo,
        link_repo=link_repo,
        decision_repo=decision_repo,
        plan_repo=plan_repo,
        call_service=call_service,
        max_attempts=settings.SPINE_OUTBOX_MAX_ATTEMPTS,
        backoff_base_seconds=settings.SPINE_OUTBOX_BACKOFF_BASE_SECONDS,
        backoff_max_seconds=settings.SPINE_OUTBOX_BACKOFF_MAX_SECONDS,
    )


SpineOutboxServiceDep = Annotated[
    SpineOutboxService, Depends(get_spine_outbox_service)
]


def get_spine_sync_service(
    stage_repo: ReleaseStageRepoDep,
    milestone_repo: ReleaseStageMilestoneRepoDep,
    project_repo: ProjectRepoDep,
    backlog_repo: BacklogItemRepoDep,
    link_repo: ExternalIdLinkRepoDep,
    log_repo: SpineCallLogRepoDep,
    user_repo: UserRepoDep,
    call_service: SpineCallServiceDep,
    outbox_service: SpineOutboxServiceDep,
    resolver: ExternalStructureResolverDep,
    stage_progress_repo: StageProgressRepoDep,
    presentation_outcome_repo: PresentationOutcomeRepoDep,
    task_repo: TaskRepoDep,
    decision_repo: DecisionRepoDep,
    section_repo: ProjectSectionRepoDep,
) -> SpineSyncService:
    return SpineSyncService(
        stage_repo=stage_repo,
        milestone_repo=milestone_repo,
        project_repo=project_repo,
        backlog_repo=backlog_repo,
        link_repo=link_repo,
        log_repo=log_repo,
        user_repo=user_repo,
        call_service=call_service,
        outbox_service=outbox_service,
        resolver=resolver,
        project_structures_path=settings.SPINE_PROJECT_STRUCTURES_PATH,
        stage_progress_repo=stage_progress_repo,
        presentation_outcome_repo=presentation_outcome_repo,
        task_repo=task_repo,
        decision_repo=decision_repo,
        section_repo=section_repo,
    )


SpineSyncServiceDep = Annotated[
    SpineSyncService, Depends(get_spine_sync_service)
]


def get_spine_assignment_fact_repo(
    session: DbSession,
) -> SpineAssignmentRepository:
    """Замороженные факты заданий сверху (Г11, §3.7)."""
    return SqlAlchemySpineAssignmentRepository(session)


SpineAssignmentFactRepoDep = Annotated[
    SpineAssignmentRepository, Depends(get_spine_assignment_fact_repo)
]


def get_spine_assignment_service(
    assignment_repo: SpineAssignmentFactRepoDep,
    call_service: SpineCallServiceDep,
) -> SpineAssignmentService:
    """Задание сверху (Г11, §3.7): факт задания + вызов СОД.

    Факт задания (`spine_assignment`) нужен, чтобы `assigned_at` и тело
    фиксировались один раз: иначе повтор после недоставленного ответа даёт
    другой `payload_hash` при том же `external_id` → `409`, который человек
    видит как ложное расхождение (аудит Г11, B1). Он же хранит исход разбора
    ответа, поэтому повтор гасится только доказанным `applied`/`duplicate`
    (аудит Г11, M2). Журнал вызовов пишет `SpineCallService`.
    """
    return SpineAssignmentService(
        assignment_repo=assignment_repo,
        call_service=call_service,
    )


SpineAssignmentServiceDep = Annotated[
    SpineAssignmentService, Depends(get_spine_assignment_service)
]


def get_management_decision_service(
    decision_repo: ManagementDecisionRepoDep,
    plan_repo: ImplementationPlanRepoDep,
    backlog_repo: BacklogItemRepoDep,
    stage_repo: ReleaseStageRepoDep,
    sync_service: SpineSyncServiceDep,
) -> ManagementDecisionService:
    return ManagementDecisionService(
        decision_repo=decision_repo,
        plan_repo=plan_repo,
        backlog_repo=backlog_repo,
        stage_repo=stage_repo,
        sync_service=sync_service,
    )


def get_spine_artifact_service(
    log_repo: SpineCallLogRepoDep,
    storage_port: StoragePortDep,
) -> SpineArtifactService:
    return SpineArtifactService(
        storage_port=storage_port, log_repo=log_repo
    )


def get_backlog_item_service(
    backlog_repo: BacklogItemRepoDep,
    stage_repo: ReleaseStageRepoDep,
    premise_repo: PremiseRepoDep,
    decision_repo: DecisionRepoDep,
    section_repo: ProjectSectionRepoDep,
) -> BacklogItemService:
    """Сервис 5.1, регистрируется в DI для панели решений/5.3."""
    return BacklogItemService(
        backlog_repo=backlog_repo,
        stage_repo=stage_repo,
        premise_repo=premise_repo,
        decision_repo=decision_repo,
        section_repo=section_repo,
    )


def get_project_section_service(
    section_repo: ProjectSectionRepoDep,
) -> ProjectSectionService:
    """Сервис разделов проекта (R1.3); роуты справочника — подзадача R2.6."""
    return ProjectSectionService(section_repo=section_repo)


def get_project_service(
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
    user_repo: UserRepoDep,
) -> ProjectService:
    """Сервис проекта: создание и смена владельца с двойной записью (П-1).

    `user_repo` нужен смене владельца: целевого пользователя проверяем до
    записи (аудит F-1) — иначе несуществующий UUID падает `IntegrityError` (500).
    """
    return ProjectService(
        project_repo=project_repo,
        member_repo=member_repo,
        user_repo=user_repo,
    )


def get_project_member_service(
    member_repo: ProjectMemberRepoDep,
    section_repo: ProjectSectionRepoDep,
    member_section_repo: ProjectMemberSectionRepoDep,
    project_repo: ProjectRepoDep,
    user_repo: UserRepoDep,
) -> ProjectMemberService:
    """Сервис состава проекта и дисциплин участника (R2.5, R1.4).

    `project_repo` и `user_repo` нужны управлению составом: проект проверяется
    до записи (иначе 404 приходит из репозитория, а не из домена), а участник
    добавляется по email **существующего** пользователя — учётки создаёт
    `POST /api/users` (R2.7), не состав проекта.
    """
    return ProjectMemberService(
        member_repo=member_repo,
        section_repo=section_repo,
        member_section_repo=member_section_repo,
        project_repo=project_repo,
        user_repo=user_repo,
    )


ManagementDecisionServiceDep = Annotated[
    ManagementDecisionService, Depends(get_management_decision_service)
]
SpineArtifactServiceDep = Annotated[
    SpineArtifactService, Depends(get_spine_artifact_service)
]
BacklogItemServiceDep = Annotated[
    BacklogItemService, Depends(get_backlog_item_service)
]
ProjectSectionServiceDep = Annotated[
    ProjectSectionService, Depends(get_project_section_service)
]
ProjectServiceDep = Annotated[ProjectService, Depends(get_project_service)]
ProjectMemberServiceDep = Annotated[
    ProjectMemberService, Depends(get_project_member_service)
]


# ---------- Шаг 5.3: pull К3/К4/К5 и чтение для ГИПа ----------


def get_release_stage_view_service(
    stage_repo: ReleaseStageRepoDep,
    milestone_repo: ReleaseStageMilestoneRepoDep,
    backlog_repo: BacklogItemRepoDep,
    progress_repo: StageProgressRepoDep,
    outcome_repo: PresentationOutcomeRepoDep,
    decision_repo: DecisionRepoDep,
    rfi_link_repo: BacklogItemRfiLinkRepoDep,
    link_repo: ExternalIdLinkRepoDep,
    task_repo: TaskRepoDep,
) -> ReleaseStageViewService:
    """Обзор этапа: последние снимки К3/К4, исходы К5, привязка элементов."""
    return ReleaseStageViewService(
        stage_repo=stage_repo,
        milestone_repo=milestone_repo,
        backlog_repo=backlog_repo,
        progress_repo=progress_repo,
        outcome_repo=outcome_repo,
        decision_repo=decision_repo,
        rfi_link_repo=rfi_link_repo,
        link_repo=link_repo,
        task_repo=task_repo,
    )


def get_backlog_item_rfi_link_service(
    link_repo: BacklogItemRfiLinkRepoDep,
    backlog_repo: BacklogItemRepoDep,
    task_repo: TaskRepoDep,
    progress_repo: StageProgressRepoDep,
) -> BacklogItemRfiLinkService:
    """SLA-зависимости RFI ↔ элемент состава (привязка — действие ГИПа)."""
    return BacklogItemRfiLinkService(
        link_repo=link_repo,
        backlog_repo=backlog_repo,
        task_repo=task_repo,
        progress_repo=progress_repo,
    )


ReleaseStageViewServiceDep = Annotated[
    ReleaseStageViewService, Depends(get_release_stage_view_service)
]
BacklogItemRfiLinkServiceDep = Annotated[
    BacklogItemRfiLinkService, Depends(get_backlog_item_rfi_link_service)
]


def get_section_executor_plan_repo(
    session: DbSession,
) -> SectionExecutorPlanRepository:
    """Решения руководителей разделов по исполнителям (план-факт разделов)."""
    return SqlAlchemySectionExecutorPlanRepository(session)


SectionExecutorPlanRepoDep = Annotated[
    SectionExecutorPlanRepository, Depends(get_section_executor_plan_repo)
]


def get_section_executor_plan_service(
    stage_repo: ReleaseStageRepoDep,
    progress_repo: StageProgressRepoDep,
    section_repo: ProjectSectionRepoDep,
    member_repo: ProjectMemberRepoDep,
    member_section_repo: ProjectMemberSectionRepoDep,
    plan_repo: SectionExecutorPlanRepoDep,
) -> SectionExecutorPlanService:
    """Планирование исполнителей: К4 (объём) + К2 (срок) + решение раздела."""
    return SectionExecutorPlanService(
        stage_repo=stage_repo,
        progress_repo=progress_repo,
        section_repo=section_repo,
        member_repo=member_repo,
        member_section_repo=member_section_repo,
        plan_repo=plan_repo,
    )


SectionExecutorPlanServiceDep = Annotated[
    SectionExecutorPlanService, Depends(get_section_executor_plan_service)
]


# ---------- Пакет 1 методик: RACI + проекция Эйзенхауэра (шаги 1.2, 1.4) ----------


def get_raci_repo(session: DbSession) -> RaciAssignmentRepository:
    """RACI-роли A/C/I на объектах проекта (`raci_assignments`, шаг 1.1)."""
    return SqlAlchemyRaciAssignmentRepository(session)


RaciRepoDep = Annotated[RaciAssignmentRepository, Depends(get_raci_repo)]


def get_raci_service(
    raci_repo: RaciRepoDep,
    task_repo: TaskRepoDep,
    member_repo: ProjectMemberRepoDep,
    member_section_repo: ProjectMemberSectionRepoDep,
    section_repo: ProjectSectionRepoDep,
    user_repo: UserRepoDep,
) -> RaciService:
    """Роли задачи: R — `assignee`, A/C/I — `raci_assignments`, предложение по разделам."""
    return RaciService(
        raci_repo=raci_repo,
        task_repo=task_repo,
        member_repo=member_repo,
        member_section_repo=member_section_repo,
        section_repo=section_repo,
        user_repo=user_repo,
    )


RaciServiceDep = Annotated[RaciService, Depends(get_raci_service)]


def get_priority_matrix_service(
    task_repo: TaskRepoDep,
    decision_repo: DecisionRepoDep,
    goal_repo: GoalRepoDep,
) -> PriorityMatrixService:
    """Read-only проекция Эйзенхауэра: важность × срочность задач проекта."""
    return PriorityMatrixService(
        task_repo=task_repo,
        decision_repo=decision_repo,
        goal_repo=goal_repo,
    )


PriorityMatrixServiceDep = Annotated[
    PriorityMatrixService, Depends(get_priority_matrix_service)
]


# ---------- Пакет 2 методик: дерево причин, действия, разбор цикла ----------


def get_root_cause_repo(session: DbSession) -> RootCauseRepository:
    """Узлы дерева причин (`root_cause_nodes`, DOMAIN §6.1)."""
    return SqlAlchemyRootCauseRepository(session)


RootCauseRepoDep = Annotated[RootCauseRepository, Depends(get_root_cause_repo)]


def get_corrective_action_repo(
    session: DbSession,
) -> CorrectiveActionRepository:
    """Корректирующие действия (`corrective_actions`, DOMAIN §6.2)."""
    return SqlAlchemyCorrectiveActionRepository(session)


CorrectiveActionRepoDep = Annotated[
    CorrectiveActionRepository, Depends(get_corrective_action_repo)
]


def get_root_cause_service(
    root_cause_repo: RootCauseRepoDep,
    presentation_outcome_repo: PresentationOutcomeRepoDep,
    release_stage_repo: ReleaseStageRepoDep,
    stop_flag_repo: StopFlagRepoDep,
    revision_repo: RevisionRepoDep,
    document_repo: DocumentRepoDep,
    task_repo: TaskRepoDep,
) -> RootCauseService:
    """Дерево причин: источник проверяется по факту до записи узла."""
    return RootCauseService(
        root_cause_repo=root_cause_repo,
        presentation_outcome_repo=presentation_outcome_repo,
        release_stage_repo=release_stage_repo,
        stop_flag_repo=stop_flag_repo,
        revision_repo=revision_repo,
        document_repo=document_repo,
        task_repo=task_repo,
    )


RootCauseServiceDep = Annotated[
    RootCauseService, Depends(get_root_cause_service)
]


def get_corrective_action_service(
    action_repo: CorrectiveActionRepoDep,
    root_cause_repo: RootCauseRepoDep,
    release_stage_repo: ReleaseStageRepoDep,
    goal_repo: GoalRepoDep,
    task_repo: TaskRepoDep,
) -> CorrectiveActionService:
    """Корректирующие действия: approve создаёт черновик Goal/Task."""
    return CorrectiveActionService(
        action_repo=action_repo,
        root_cause_repo=root_cause_repo,
        release_stage_repo=release_stage_repo,
        goal_repo=goal_repo,
        task_repo=task_repo,
    )


CorrectiveActionServiceDep = Annotated[
    CorrectiveActionService, Depends(get_corrective_action_service)
]


def get_cycle_review_service(
    stage_repo: ReleaseStageRepoDep,
    progress_repo: StageProgressRepoDep,
    outcome_repo: PresentationOutcomeRepoDep,
    action_repo: CorrectiveActionRepoDep,
) -> CycleReviewService:
    """Read-only «разбор цикла»: факты К3/К4/К5 и действия этапа."""
    return CycleReviewService(
        stage_repo=stage_repo,
        progress_repo=progress_repo,
        outcome_repo=outcome_repo,
        action_repo=action_repo,
    )


CycleReviewServiceDep = Annotated[
    CycleReviewService, Depends(get_cycle_review_service)
]
