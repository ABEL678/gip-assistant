"""Все ORM-модели (см. ТЗ 3.0, раздел 4.3)."""

from backend.src.adapters.db.models.action import ActionModel
from backend.src.adapters.db.models.agent_log import AgentLogModel
from backend.src.adapters.db.models.agent_tool_audit import AgentToolAuditModel
from backend.src.adapters.db.models.backlog_item import BacklogItemModel
from backend.src.adapters.db.models.backlog_item_premise import BacklogItemPremiseModel
from backend.src.adapters.db.models.backlog_item_rfi_link import (
    BacklogItemRfiLinkModel,
)
from backend.src.adapters.db.models.cde import (
    CdeCommentModel,
    CdeHistoryStatusModel,
    CdeHistorySummaryModel,
    CdeKitModel,
    CdePlanDrawingModel,
    CdePlanKitModel,
    CdePlanUploadLogModel,
    CdeSheetModel,
    CdeSyncLogModel,
    CdeUiExclusionModel,
)
from backend.src.adapters.db.models.change import ChangeModel
from backend.src.adapters.db.models.cross_task import CrossTask
from backend.src.adapters.db.models.decision import DecisionModel
from backend.src.adapters.db.models.decision_goal import DecisionGoalModel
from backend.src.adapters.db.models.decision_journal import (
    DecisionJournalModel,
    RfiEscalationProposalModel,
)
from backend.src.adapters.db.models.decision_link import DecisionLinkModel
from backend.src.adapters.db.models.decision_norm import DecisionNormModel
from backend.src.adapters.db.models.decision_premise import DecisionPremiseModel
from backend.src.adapters.db.models.document import DocumentModel
from backend.src.adapters.db.models.document_link import DocumentLinkModel
from backend.src.adapters.db.models.document_type import DocumentTypeModel
from backend.src.adapters.db.models.document_version import DocumentVersionModel
from backend.src.adapters.db.models.email_verification_token import (
    EmailVerificationTokenModel,
)
from backend.src.adapters.db.models.entity import EntityModel
from backend.src.adapters.db.models.entity_type import EntityTypeModel
from backend.src.adapters.db.models.executor import Executor
from backend.src.adapters.db.models.external_id_link import ExternalIdLinkModel
from backend.src.adapters.db.models.goal import GoalModel
from backend.src.adapters.db.models.goal_premise import GoalPremiseModel
from backend.src.adapters.db.models.implementation_plan import (
    ImplementationPlanItemModel,
    ImplementationPlanModel,
)
from backend.src.adapters.db.models.import_log import ImportLog
from backend.src.adapters.db.models.llm_call_log import LLMCallLogModel
from backend.src.adapters.db.models.llm_settings import LLMSettingsModel
from backend.src.adapters.db.models.management_decision import (
    ManagementDecisionModel,
)
from backend.src.adapters.db.models.mcp_security import (
    GatewayServiceTokenModel,
    McpAgentTokenModel,
    McpServiceSubjectModel,
    ToolCallLogModel,
)
from backend.src.adapters.db.models.norm import NormModel
from backend.src.adapters.db.models.organization import Organization
from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.presentation_outcome import (
    PresentationOutcomeModel,
)
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.project_member import ProjectMember
from backend.src.adapters.db.models.project_member_section import ProjectMemberSection
from backend.src.adapters.db.models.project_section import ProjectSection
from backend.src.adapters.db.models.project_standard import ProjectStandardModel
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.models.release_stage_milestone import (
    ReleaseStageMilestoneModel,
)
from backend.src.adapters.db.models.release_stage_result import ReleaseStageResultModel
from backend.src.adapters.db.models.result import ResultModel
from backend.src.adapters.db.models.result_goal import ResultGoalModel
from backend.src.adapters.db.models.revision import RevisionModel
from backend.src.adapters.db.models.revision_decision import RevisionDecisionModel
from backend.src.adapters.db.models.revoked_token import RevokedTokenModel
from backend.src.adapters.db.models.section_executor_plan import (
    SectionExecutorPlanModel,
)
from backend.src.adapters.db.models.section_executor_plan_history import (
    SectionExecutorPlanHistoryModel,
)
from backend.src.adapters.db.models.spine_assignment import SpineAssignmentModel
from backend.src.adapters.db.models.spine_call_log import SpineCallLogModel
from backend.src.adapters.db.models.spine_outbox import SpineOutboxModel
from backend.src.adapters.db.models.stage_progress import StageProgressModel
from backend.src.adapters.db.models.standard_goal import StandardGoalModel
from backend.src.adapters.db.models.stop_flag import StopFlagModel
from backend.src.adapters.db.models.task import Task
from backend.src.adapters.db.models.task_status_history import TaskStatusHistory
from backend.src.adapters.db.models.user import User

__all__ = [
    "ActionModel",
    "AgentLogModel",
    "AgentToolAuditModel",
    "BacklogItemModel",
    "BacklogItemPremiseModel",
    "BacklogItemRfiLinkModel",
    "CdeCommentModel",
    "CdeHistoryStatusModel",
    "CdeHistorySummaryModel",
    "CdeKitModel",
    "CdePlanDrawingModel",
    "CdePlanKitModel",
    "CdePlanUploadLogModel",
    "CdeSheetModel",
    "CdeSyncLogModel",
    "CdeUiExclusionModel",
    "ChangeModel",
    "CrossTask",
    "DecisionGoalModel",
    "DecisionJournalModel",
    "DecisionLinkModel",
    "DecisionModel",
    "DecisionNormModel",
    "DecisionPremiseModel",
    "DocumentLinkModel",
    "DocumentModel",
    "DocumentTypeModel",
    "DocumentVersionModel",
    "EmailVerificationTokenModel",
    "EntityModel",
    "EntityTypeModel",
    "Executor",
    "ExternalIdLinkModel",
    "GatewayServiceTokenModel",
    "GoalModel",
    "GoalPremiseModel",
    "ImportLog",
    "ImplementationPlanItemModel",
    "ImplementationPlanModel",
    "LLMCallLogModel",
    "LLMSettingsModel",
    "ManagementDecisionModel",
    "McpAgentTokenModel",
    "McpServiceSubjectModel",
    "NormModel",
    "Organization",
    "PremiseModel",
    "PresentationOutcomeModel",
    "Project",
    "ProjectMember",
    "ProjectMemberSection",
    "ProjectSection",
    "ProjectStandardModel",
    "ReleaseStageMilestoneModel",
    "ReleaseStageModel",
    "ReleaseStageResultModel",
    "RevisionDecisionModel",
    "RevisionModel",
    "ResultGoalModel",
    "ResultModel",
    "RfiEscalationProposalModel",
    "RevokedTokenModel",
    "SectionExecutorPlanHistoryModel",
    "SectionExecutorPlanModel",
    "SpineAssignmentModel",
    "SpineCallLogModel",
    "SpineOutboxModel",
    "StageProgressModel",
    "StandardGoalModel",
    "StopFlagModel",
    "Task",
    "TaskStatusHistory",
    "ToolCallLogModel",
    "User",
]
