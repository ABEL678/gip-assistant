import { type TaskStatus } from "./tasksApi"
import { apiClient } from "./client"
import type {
  DecisionJournalEntry,
  ProposalRejectPayload,
} from "./proposalReviewApi"

// ====== Типы ======

export type RfiState =
  | "open"
  | "sent"
  | "answered"
  | "registered"
  | "closed"
  | "escalated"

export const RFI_STATE_LABELS: Record<RfiState, string> = {
  open: "Открыт",
  sent: "Отправлен",
  answered: "Отвечен",
  registered: "Зарегистрирован",
  closed: "Закрыт",
  escalated: "Эскалирован",
}

export interface Rfi {
  id: string
  project_id: string
  title: string
  rfi_cause_decision_id: string | null
  rfi_cause_goal_id: string | null
  rfi_due_date: string | null
  rfi_state: RfiState
  deadline: string | null
  assignee_id: string | null
  is_complex: boolean
  status: TaskStatus
  sort_order: number
  source: string
  created_at: string | null
  updated_at: string | null
  premise_ids: string[]
  /** След «утверждено из предложения» (G-B06); null у обычных RFI. */
  source_proposal_id: string | null
  proposal_approved_by: string | null
  proposal_approved_at: string | null
}

export interface RfiCreate {
  title: string
  rfi_cause_decision_id?: string | null
  rfi_cause_goal_id?: string | null
  rfi_due_date?: string | null
  rfi_state?: RfiState
  // ниже — поля контракта, формой 6.12d не отправляются:
  deadline?: string | null
  assignee_id?: string | null
  is_complex?: boolean
}

export type RfiUpdate = Partial<RfiCreate>

export type RfiProposalAction = "create" | "escalate"

export interface RfiProposal {
  id: string | null // DTO nullable; сервис заполняет uuid5 всегда
  action: RfiProposalAction
  rule: string
  formulation: string
  rationale: string | null
  reason_decision_id: string | null
  reason_goal_id: string | null // «когда данных нет»: причина — Goal с вердиктом no_data
  existing_rfi_id: string | null
  rfi_due_date: string | null
  /** Ревью предложения (G-B06): отклонённое возвращается с этим следом. */
  status: "active" | "rejected"
  rejected_by: string | null
  rejected_at: string | null
  rejection_reason: string | null
}

export function proposalKey(p: RfiProposal): string {
  return `${p.id ?? "no-id"}:${p.reason_decision_id ?? p.reason_goal_id ?? p.existing_rfi_id ?? ""}`
}

/**
 * Форматирует дату из ISO-вида `YYYY-MM-DD` в `DD.MM.YYYY`.
 * Разбор по частям вместо `new Date(...)`: строка без времени парсится
 * как UTC и в поясах западнее UTC даёт сдвиг на день.
 */
export function formatIsoDate(value: string | null): string {
  if (!value) return "—"
  const [year, month, day] = value.split("-")
  if (!year || !month || !day) return value
  return `${day}.${month}.${year}`
}

export interface RfiProposalApprove {
  formulation: string
  rationale?: string | null
  // Причина ровно одна: решение XOR цель (проверяет DTO на сервере)
  rfi_cause_decision_id?: string | null
  rfi_cause_goal_id?: string | null
  rfi_due_date: string
  rfi_state?: RfiState
  /** Идентификатор предложения для следа «утверждено из предложения». */
  proposal_id?: string | null
}

// ====== API-клиент ======

export const rfiApi = {
  async fetchRfis(projectId: string): Promise<Rfi[]> {
    const { data } = await apiClient.get<Rfi[]>(`/projects/${projectId}/rfis`)
    return data
  },

  async fetchRfiProposals(projectId: string): Promise<RfiProposal[]> {
    const { data } = await apiClient.get<RfiProposal[]>(
      `/projects/${projectId}/rfis/proposals`,
    )
    return data
  },

  async createRfi(projectId: string, payload: RfiCreate): Promise<Rfi> {
    const { data } = await apiClient.post<Rfi>(
      `/projects/${projectId}/rfis`,
      payload,
    )
    return data
  },

  async getRfi(rfiId: string): Promise<Rfi> {
    const { data } = await apiClient.get<Rfi>(`/rfis/${rfiId}`)
    return data
  },

  async updateRfi(rfiId: string, payload: RfiUpdate): Promise<Rfi> {
    const { data } = await apiClient.patch<Rfi>(`/rfis/${rfiId}`, payload)
    return data
  },

  async deleteRfi(rfiId: string): Promise<void> {
    await apiClient.delete(`/rfis/${rfiId}`)
  },

  async createFromProposal(
    projectId: string,
    payload: RfiProposalApprove,
  ): Promise<Rfi> {
    const { data } = await apiClient.post<Rfi>(
      `/projects/${projectId}/rfis/from-proposal`,
      payload,
    )
    return data
  },

  /** Отклонение эфемерного предложения RFI: сохраняется на сервере (G-B06). */
  async rejectRfiProposal(
    projectId: string,
    payload: ProposalRejectPayload,
  ): Promise<DecisionJournalEntry> {
    const { data } = await apiClient.post<DecisionJournalEntry>(
      `/projects/${projectId}/rfis/proposals/reject`,
      payload,
    )
    return data
  },

  async escalateRfi(rfiId: string): Promise<Rfi> {
    const { data } = await apiClient.post<Rfi>(`/rfis/${rfiId}/escalate`)
    return data
  },
}
