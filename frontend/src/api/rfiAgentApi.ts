import { apiClient } from "./client"
import { type RfiState } from "./rfiApi"
import {
  fetchDecisionJournal,
  type RfiProposalDecisionPayload,
} from "./proposalReviewApi"
import { formatDecisionTimestamp } from "@/lib/decisionTrace"

export type {
  DecisionJournalEntry,
  DecisionJournalFilters,
  RfiProposalDecisionPayload,
} from "./proposalReviewApi"

// ====== Типы (контракт G-B05/G-B06, mpi_wave0_rfi_api_contract.md) ======

export interface RfiOverdueProjection {
  id: string
  project_id: string
  title: string
  rfi_due_date: string
  rfi_state: RfiState | null
}

/** Устаревшее поле ответа run: мутаций в run нет, всегда пусто. */
export interface RfiAgentEscalated {
  id: string
  title: string
  rfi_state: RfiState | null
}

/** Пункт предложения эскалации: основание и последствие (RfiEscalationItemRead). */
export interface RfiEscalationItem {
  rfi_id: string
  title: string
  rfi_state: string | null
  rfi_due_date: string | null
  days_overdue: number
  basis: string
  consequence: string
  cause_type: string | null
  cause_id: string | null
}

/**
 * Ответ POST /projects/{id}/agents/rfi/run: только предпросмотр.
 * `status="proposed"` — предложение создано/переиспользовано; `status="empty"`
 * — эскалировать нечего, `proposal_id=null`.
 */
export interface RfiAgentRunResult {
  project_id: string
  agent_name: string
  checked: number
  status: "proposed" | "empty"
  proposal_id: string | null
  items: RfiEscalationItem[]
  /** Устаревшее: всегда пусто (run не меняет rfi_state). */
  escalated: RfiAgentEscalated[]
  /** Устаревшее: всегда пусто. */
  failed: string[]
  log_id: string | null
}

export type RfiEscalationProposalStatus = "proposed" | "confirmed" | "rejected"

export interface RfiEscalationOutcomeItem {
  rfi_id: string
  previous_state: string | null
  new_state: string | null
  result: string
}

export interface RfiEscalationOutcome {
  escalated: RfiEscalationOutcomeItem[]
  escalated_count: number
}

/** RfiEscalationProposalRead. */
export interface RfiEscalationProposal {
  id: string
  project_id: string
  status: RfiEscalationProposalStatus
  items: RfiEscalationItem[]
  created_by: string | null
  created_at: string | null
  updated_at: string | null
  decided_by: string | null
  decided_at: string | null
  reason: string | null
  outcome: RfiEscalationOutcome | null
}

export interface AgentLogEntry {
  id: string
  agent_name: string
  actor_user_id: string | null
  project_id: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  result: string
  error: string | null
  evidence: Record<string, unknown> | null
  created_at: string
}

export const RFI_ESCALATION_ENTITY_TYPE = "rfi_escalation_proposal"

// ====== Подписи (словарь комплекса) ======

export const AGENT_NAME_LABELS: Record<string, string> = {
  rfi_agent: "Агент RFI",
}

export const AGENT_ACTION_LABELS: Record<string, string> = {
  run: "Запуск анализа (предпросмотр)",
  list_overdue: "Проверка просрочки",
  propose_escalation: "Предложение эскалации",
  confirm_escalation: "Эскалация подтверждена",
  reject_escalation: "Эскалация отклонена",
  escalate_rfi: "Эскалация RFI (вручную)",
  manual_escalation: "Эскалация RFI вручную (ГИП/ADMIN)",
}

export const AGENT_RESULT_LABELS: Record<string, string> = {
  success: "Успешно",
  proposed: "Предложение сформировано",
  partial: "Частично",
  failed: "Ошибка",
  skipped: "Нечего делать",
}

export const PROPOSAL_STATUS_LABELS: Record<string, string> = {
  proposed: "Ожидает решения",
  confirmed: "Подтверждено",
  rejected: "Отклонено",
}

export const JOURNAL_ACTION_LABELS: Record<string, string> = {
  propose_escalation: "Агент предложил эскалацию RFI",
  confirm_escalation: "Эскалация RFI подтверждена",
  reject_escalation: "Эскалация RFI отклонена",
  manual_escalation: "Эскалация RFI вручную",
  reject_proposal: "Предложение отклонено",
  approve_from_proposal: "Сущность утверждена из предложения",
  status_transition: "Переход статуса",
}

export const ESCALATION_RESULT_LABELS: Record<string, string> = {
  success: "эскалация применена",
  failed: "ошибка применения",
  skipped: "пропущено",
}

/**
 * Что делает агент RFI (G-B05). Раньше здесь было «эскалация RFI (единственная
 * мутация)» — теперь run только analyzes и формирует предложение; изменение
 * `rfi_state` выполняет подтверждение уполномоченного пользователя (ГИП/ADMIN).
 */
export const RFI_AGENT_ALLOWED_ACTIONS: Record<string, string> = {
  list_overdue: "поиск просроченных RFI",
  propose_escalation: "формирование предложения эскалации",
}

export const RFI_AGENT_DECISION_RULE =
  "предложение → подтверждение уполномоченным пользователем (ГИП или ADMIN)"

/** Совместимость: ISO-datetime → локальные дата и время `DD.MM.YYYY, HH:MM`. */
export const formatLogTimestamp = formatDecisionTimestamp

// ====== API-клиент ======

export const rfiAgentApi = {
  async fetchOverdue(projectId: string): Promise<RfiOverdueProjection[]> {
    const { data } = await apiClient.get<RfiOverdueProjection[]>(
      "/agents/rfi/overdue",
      { params: { project_id: projectId } },
    )
    return data
  },

  async fetchLog(
    projectId: string,
    limit = 20,
  ): Promise<AgentLogEntry[]> {
    const { data } = await apiClient.get<AgentLogEntry[]>(
      "/agents/rfi/log",
      { params: { project_id: projectId, limit } },
    )
    return data
  },

  /** Запуск анализа: только предпросмотр/предложение, rfi_state не меняется. */
  async run(projectId: string): Promise<RfiAgentRunResult> {
    const { data } = await apiClient.post<RfiAgentRunResult>(
      `/projects/${projectId}/agents/rfi/run`,
    )
    return data
  },

  async fetchProposals(
    projectId: string,
    status?: RfiEscalationProposalStatus,
    limit = 50,
  ): Promise<RfiEscalationProposal[]> {
    const { data } = await apiClient.get<RfiEscalationProposal[]>(
      `/projects/${projectId}/agents/rfi/proposals`,
      { params: { status, limit } },
    )
    return data
  },

  /** Подтверждение эскалации — только GIP/ADMIN; идемпотентно на сервере. */
  async confirmProposal(
    projectId: string,
    payload: RfiProposalDecisionPayload,
  ): Promise<RfiEscalationProposal> {
    const { data } = await apiClient.post<RfiEscalationProposal>(
      `/projects/${projectId}/agents/rfi/proposals/confirm`,
      payload,
    )
    return data
  },

  /** Отклонение предложения — только GIP/ADMIN; RFI не меняются, отказ сохраняется. */
  async rejectProposal(
    projectId: string,
    payload: RfiProposalDecisionPayload,
  ): Promise<RfiEscalationProposal> {
    const { data } = await apiClient.post<RfiEscalationProposal>(
      `/projects/${projectId}/agents/rfi/proposals/reject`,
      payload,
    )
    return data
  },

  /** Единый журнал решений проекта (новые первыми). */
  fetchDecisionJournal,
}
