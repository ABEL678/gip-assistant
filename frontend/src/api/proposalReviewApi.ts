import { apiClient } from "./client"

// ====== Общие типы ревью предложений (G-B05/G-B06) ======

/** Тело `POST /projects/{id}/<goals|decisions|rfis>/proposals/reject`. */
export interface ProposalRejectPayload {
  proposal_id: string
  /** Причина до 2000 символов; пустая строка трактуется сервером как null. */
  reason?: string | null
}

/** Тело confirm/reject предложения эскалации RFI (`ProposalDecisionIn`). */
export interface RfiProposalDecisionPayload extends ProposalRejectPayload {}

/**
 * Ответ reject эфемерного предложения и запись журнала решений
 * (`DecisionJournalRead`, G-B06).
 */
export interface DecisionJournalEntry {
  id: string
  project_id: string
  action: string
  entity_type: string
  entity_id: string | null
  proposal_id: string | null
  actor_user_id: string | null
  actor_role: string | null
  reason: string | null
  from_status: string | null
  to_status: string | null
  details: Record<string, unknown> | null
  created_at: string
}

export interface DecisionJournalFilters {
  entity_type?: string
  entity_id?: string
  action?: string
  proposal_id?: string
  limit?: number
}

/** Единый журнал решений проекта (новые первыми). */
export async function fetchDecisionJournal(
  projectId: string,
  filters: DecisionJournalFilters = {},
): Promise<DecisionJournalEntry[]> {
  const { data } = await apiClient.get<DecisionJournalEntry[]>(
    `/projects/${projectId}/decision-journal`,
    { params: filters },
  )
  return data
}
