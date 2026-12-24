import { apiClient } from "./client"

// G-F05: чтение плана реализации (G-B08) для сквозного следа.
// Фактические поля — backend/src/application/dto/management_decision.py:
// ImplementationPlanRead / ImplementationPlanItemRead.

export type ImplementationPlanStatus = "draft" | "ready" | "sent" | "failed"

export interface ImplementationPlanItem {
  id: string
  implementation_plan_id: string
  /** Ссылка на элемент состава работ (BacklogItem), не на задачу Task. */
  backlog_item_id: string
  plan_start_date: string
  plan_end_date: string
  /** Decimal из backend приходит числом или строкой. */
  man_hours: number | string
  dod_criteria: string[]
  priority: number | null
  order_index: number
  created_at?: string | null
  updated_at?: string | null
}

export interface ImplementationPlan {
  id: string
  management_decision_id: string
  version: number
  status: ImplementationPlanStatus
  payload_version: string
  sent_at: string | null
  last_error: string | null
  items: ImplementationPlanItem[]
  created_at?: string | null
  updated_at?: string | null
}

export const implementationPlanApi = {
  /** `GET /api/projects/{project_id}/management-decisions/{decision_id}/implementation-plans` */
  async listByDecision(
    projectId: string,
    decisionId: string,
  ): Promise<ImplementationPlan[]> {
    const { data } = await apiClient.get<ImplementationPlan[]>(
      `/projects/${projectId}/management-decisions/${decisionId}/implementation-plans`,
    )
    return data
  },
}
