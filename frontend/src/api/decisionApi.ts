import { apiClient } from "./client"
import type {
  DecisionJournalEntry,
  ProposalRejectPayload,
} from "./proposalReviewApi"

// ====== Типы ======

export type DecisionState = "plan" | "in_progress" | "accepted" | "cancelled" | "replaced"

/** Статус эфемерного предложения (G-B06): `active | rejected`. */
export type DecisionProposalReviewStatus = "active" | "rejected"

export const DECISION_STATE_LABELS: Record<DecisionState, string> = {
  plan: "План",
  in_progress: "В работе",
  accepted: "Принято",
  cancelled: "Отменено",
  replaced: "Заменено",
}

export interface Decision {
  id: string
  project_id: string
  formulation: string
  rationale: string | null
  context: string | null
  deadline: string | null
  state: DecisionState
  premise_ids: string[]
  goal_ids: string[]
  created_by: string | null
  created_at: string | null
  updated_at: string | null
  /** След «утверждено из предложения» (G-B06); null у обычных решений. */
  source_proposal_id: string | null
  proposal_approved_by: string | null
  proposal_approved_at: string | null
}

export interface DecisionCreate {
  formulation: string
  rationale?: string | null
  context?: string | null
  deadline?: string | null
  state?: DecisionState
  premise_ids?: string[]
  goal_ids?: string[]
}

export interface DecisionUpdate {
  formulation?: string
  rationale?: string | null
  context?: string | null
  deadline?: string | null
  state?: DecisionState
  premise_ids?: string[] | null
  goal_ids?: string[] | null
}

export interface DecisionProposal {
  id: string
  formulation: string
  rationale: string | null
  state: DecisionState
  premise_ids: string[]
  goal_ids: string[]
  rule: string
  /** Ревью предложения (G-B06): отклонённое возвращается с этим следом. */
  status: DecisionProposalReviewStatus
  rejected_by: string | null
  rejected_at: string | null
  rejection_reason: string | null
}

export interface DecisionProposalApprove {
  formulation: string
  rationale?: string | null
  premise_ids?: string[]
  goal_ids?: string[]
  /** Идентификатор предложения для следа «утверждено из предложения». */
  proposal_id?: string | null
}

// ====== API-клиент ======

export const decisionApi = {
  async fetchDecisions(projectId: string): Promise<Decision[]> {
    const { data } = await apiClient.get<Decision[]>(
      `/projects/${projectId}/decisions`,
    )
    return data
  },

  async fetchDecisionsProposals(projectId: string): Promise<DecisionProposal[]> {
    const { data } = await apiClient.get<DecisionProposal[]>(
      `/projects/${projectId}/decisions/proposals`,
    )
    return data
  },

  async createDecision(
    projectId: string,
    payload: DecisionCreate,
  ): Promise<Decision> {
    const { data } = await apiClient.post<Decision>(
      `/projects/${projectId}/decisions`,
      payload,
    )
    return data
  },

  async getDecision(decisionId: string): Promise<Decision> {
    const { data } = await apiClient.get<Decision>(`/decisions/${decisionId}`)
    return data
  },

  async updateDecision(
    decisionId: string,
    payload: DecisionUpdate,
  ): Promise<Decision> {
    const { data } = await apiClient.patch<Decision>(
      `/decisions/${decisionId}`,
      payload,
    )
    return data
  },

  async deleteDecision(decisionId: string): Promise<void> {
    await apiClient.delete(`/decisions/${decisionId}`)
  },

  async createFromProposal(
    projectId: string,
    payload: DecisionProposalApprove,
  ): Promise<Decision> {
    const { data } = await apiClient.post<Decision>(
      `/projects/${projectId}/decisions/from-proposal`,
      payload,
    )
    return data
  },

  /** Отклонение предложения решения: сохраняется на сервере, возвращает запись журнала. */
  async rejectDecisionProposal(
    projectId: string,
    payload: ProposalRejectPayload,
  ): Promise<DecisionJournalEntry> {
    const { data } = await apiClient.post<DecisionJournalEntry>(
      `/projects/${projectId}/decisions/proposals/reject`,
      payload,
    )
    return data
  },
}
