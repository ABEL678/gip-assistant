"""Реализации репозиториев через SQLAlchemy."""

from backend.src.adapters.db.repositories.action_repository import (
    SqlAlchemyActionRepository,
)
from backend.src.adapters.db.repositories.agent_log_repository import (
    SqlAlchemyAgentLogRepository,
)
from backend.src.adapters.db.repositories.agent_tool_audit_repo import (
    SqlAlchemyAgentToolAuditRepository,
)
from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.backlog_item_rfi_link_repo import (
    SqlAlchemyBacklogItemRfiLinkRepository,
)
from backend.src.adapters.db.repositories.change_repository import (
    SqlAlchemyChangeRepository,
)
from backend.src.adapters.db.repositories.cross_task_repo import (
    SqlAlchemyCrossTaskRepository,
)
from backend.src.adapters.db.repositories.decision_journal_repository import (
    SqlAlchemyDecisionJournalRepository,
    SqlAlchemyRfiEscalationProposalRepository,
)
from backend.src.adapters.db.repositories.decision_link_repository import (
    SqlAlchemyDecisionLinkRepository,
)
from backend.src.adapters.db.repositories.decision_norm_repository import (
    SqlAlchemyDecisionNormRepository,
)
from backend.src.adapters.db.repositories.decision_repository import (
    SqlAlchemyDecisionRepository,
)
from backend.src.adapters.db.repositories.document_link_repository import (
    SqlAlchemyDocumentLinkRepository,
)
from backend.src.adapters.db.repositories.document_repository import (
    SqlAlchemyDocumentRepository,
)
from backend.src.adapters.db.repositories.document_type_repository import (
    SqlAlchemyDocumentTypeRepository,
)
from backend.src.adapters.db.repositories.document_version_repository import (
    SqlAlchemyDocumentVersionRepository,
)
from backend.src.adapters.db.repositories.email_verification_repo import (
    SqlAlchemyEmailVerificationRepository,
)
from backend.src.adapters.db.repositories.entity_repository import (
    SqlAlchemyEntityRepository,
)
from backend.src.adapters.db.repositories.entity_type_repository import (
    SqlAlchemyEntityTypeRepository,
)
from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.repositories.external_structure_resolver import (
    SqlAlchemyExternalStructureResolver,
)
from backend.src.adapters.db.repositories.goal_repository import (
    SqlAlchemyGoalRepository,
)
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.repositories.import_log_repo import (
    SqlAlchemyImportLogRepository,
)
from backend.src.adapters.db.repositories.llm_call_log_repository import (
    SqlAlchemyLLMCallLogRepository,
)
from backend.src.adapters.db.repositories.llm_settings_repository import (
    SqlAlchemyLLMSettingsRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.repositories.mcp_security_repository import (
    SqlAlchemyGatewayServiceTokenRepository,
    SqlAlchemyMcpAgentTokenRepository,
    SqlAlchemyMcpServiceSubjectRepository,
    SqlAlchemyToolCallLogRepository,
)
from backend.src.adapters.db.repositories.norm_repository import (
    SqlAlchemyNormRepository,
)
from backend.src.adapters.db.repositories.premise_repository import (
    SqlAlchemyPremiseRepository,
)
from backend.src.adapters.db.repositories.presentation_outcome_repo import (
    SqlAlchemyPresentationOutcomeRepository,
)
from backend.src.adapters.db.repositories.project_member_repo import (
    SqlAlchemyProjectMemberRepository,
)
from backend.src.adapters.db.repositories.project_member_section_repo import (
    SqlAlchemyProjectMemberSectionRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.project_standard_repository import (
    SqlAlchemyProjectStandardRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.repositories.result_repository import (
    SqlAlchemyResultRepository,
)
from backend.src.adapters.db.repositories.revision_decision_repository import (
    SqlAlchemyRevisionDecisionRepository,
)
from backend.src.adapters.db.repositories.revision_repository import (
    SqlAlchemyRevisionRepository,
)
from backend.src.adapters.db.repositories.revoked_token_repo import (
    SqlAlchemyRevokedTokenRepository,
)
from backend.src.adapters.db.repositories.rfi_repository import (
    SqlAlchemyRfiRepository,
)
from backend.src.adapters.db.repositories.section_executor_plan_repo import (
    SqlAlchemySectionExecutorPlanRepository,
)
from backend.src.adapters.db.repositories.spine_assignment_repo import (
    SqlAlchemySpineAssignmentRepository,
)
from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.db.repositories.spine_outbox_repo import (
    SqlAlchemySpineOutboxRepository,
)
from backend.src.adapters.db.repositories.stage_progress_repo import (
    SqlAlchemyStageProgressRepository,
)
from backend.src.adapters.db.repositories.stop_flag_repository import (
    SqlAlchemyStopFlagRepository,
)
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)

__all__ = [
    "SqlAlchemyActionRepository",
    "SqlAlchemyAgentLogRepository",
    "SqlAlchemyAgentToolAuditRepository",
    "SqlAlchemyBacklogItemRepository",
    "SqlAlchemyBacklogItemRfiLinkRepository",
    "SqlAlchemyChangeRepository",
    "SqlAlchemyCrossTaskRepository",
    "SqlAlchemyDecisionLinkRepository",
    "SqlAlchemyDecisionJournalRepository",
    "SqlAlchemyDecisionNormRepository",
    "SqlAlchemyDecisionRepository",
    "SqlAlchemyDocumentLinkRepository",
    "SqlAlchemyDocumentRepository",
    "SqlAlchemyDocumentTypeRepository",
    "SqlAlchemyDocumentVersionRepository",
    "SqlAlchemyEmailVerificationRepository",
    "SqlAlchemyEntityRepository",
    "SqlAlchemyEntityTypeRepository",
    "SqlAlchemyExternalIdLinkRepository",
    "SqlAlchemyExternalStructureResolver",
    "SqlAlchemyGatewayServiceTokenRepository",
    "SqlAlchemyGoalRepository",
    "SqlAlchemyImportLogRepository",
    "SqlAlchemyImplementationPlanRepository",
    "SqlAlchemyLLMCallLogRepository",
    "SqlAlchemyLLMSettingsRepository",
    "SqlAlchemyManagementDecisionRepository",
    "SqlAlchemyMcpAgentTokenRepository",
    "SqlAlchemyMcpServiceSubjectRepository",
    "SqlAlchemyNormRepository",
    "SqlAlchemyPremiseRepository",
    "SqlAlchemyPresentationOutcomeRepository",
    "SqlAlchemyProjectMemberRepository",
    "SqlAlchemyProjectMemberSectionRepository",
    "SqlAlchemyProjectRepository",
    "SqlAlchemyProjectSectionRepository",
    "SqlAlchemyProjectStandardRepository",
    "SqlAlchemyReleaseStageMilestoneRepository",
    "SqlAlchemyReleaseStageRepository",
    "SqlAlchemyRfiRepository",
    "SqlAlchemyRfiEscalationProposalRepository",
    "SqlAlchemyResultRepository",
    "SqlAlchemyRevokedTokenRepository",
    "SqlAlchemyRevisionDecisionRepository",
    "SqlAlchemyRevisionRepository",
    "SqlAlchemySectionExecutorPlanRepository",
    "SqlAlchemySpineAssignmentRepository",
    "SqlAlchemySpineCallLogRepository",
    "SqlAlchemySpineOutboxRepository",
    "SqlAlchemyStageProgressRepository",
    "SqlAlchemyStopFlagRepository",
    "SqlAlchemyTaskRepository",
    "SqlAlchemyToolCallLogRepository",
    "SqlAlchemyUserRepository",
]
