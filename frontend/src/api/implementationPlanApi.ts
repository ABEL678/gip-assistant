import { apiClient } from "./client"
import { gipApiPaths } from "@/lib/gipApiPaths"
import type {
  ImplementationPlan,
  ImplementationPlanCreate,
  ImplementationPlanItem,
  ImplementationPlanItemCreate,
  ImplementationPlanItemUpdate,
  ImplementationPlanUpdate,
} from "./releaseStageApi"

// G-F05 + G-B08: единый API-клиент плана реализации (чтение и запись).
// Фактические поля — backend/src/application/dto/management_decision.py:
// ImplementationPlanRead / ImplementationPlanItemRead / *UpdateIn/*CreateIn.
// Типы живут в `releaseStageApi.ts` и реэкспортируются здесь, чтобы не
// дублировать контракт; импорт типов стирается при сборке (цикла нет).

export type {
  ImplementationPlan,
  ImplementationPlanItem,
  ImplementationPlanStatus,
} from "./releaseStageApi"

export type {
  ImplementationPlanCreate,
  ImplementationPlanItemCreate,
  ImplementationPlanItemUpdate,
  ImplementationPlanUpdate,
}

export const implementationPlanApi = {
  /** `GET .../management-decisions/{decision_id}/implementation-plans` — версии (новые первыми). */
  async listByDecision(
    projectId: string,
    decisionId: string,
  ): Promise<ImplementationPlan[]> {
    const { data } = await apiClient.get<ImplementationPlan[]>(
      gipApiPaths.decisionPlans(projectId, decisionId),
    )
    return data
  },

  /** `GET .../implementation-plans/{plan_id}` — план со строками (след решения). */
  async getById(projectId: string, planId: string): Promise<ImplementationPlan> {
    const { data } = await apiClient.get<ImplementationPlan>(
      gipApiPaths.plan(projectId, planId),
    )
    return data
  },

  /** `POST .../management-decisions/{decision_id}/implementation-plans` — новая версия (201). */
  async create(
    projectId: string,
    decisionId: string,
    payload: ImplementationPlanCreate = {},
  ): Promise<ImplementationPlan> {
    const { data } = await apiClient.post<ImplementationPlan>(
      gipApiPaths.decisionPlans(projectId, decisionId),
      payload,
    )
    return data
  },

  /** `PATCH .../implementation-plans/{plan_id}` — только `payload_version` (+ `reason`). */
  async update(
    projectId: string,
    planId: string,
    payload: ImplementationPlanUpdate,
  ): Promise<ImplementationPlan> {
    const { data } = await apiClient.patch<ImplementationPlan>(
      gipApiPaths.plan(projectId, planId),
      payload,
    )
    return data
  },

  /** `POST .../implementation-plans/{plan_id}/ready` — draft → ready. */
  async markReady(
    projectId: string,
    planId: string,
    reason?: string | null,
  ): Promise<ImplementationPlan> {
    const { data } = await apiClient.post<ImplementationPlan>(
      gipApiPaths.planReady(projectId, planId),
      reason ? { reason } : undefined,
    )
    return data
  },

  /** `POST .../implementation-plans/{plan_id}/items` — добавить строку (201). */
  async addItem(
    projectId: string,
    planId: string,
    payload: ImplementationPlanItemCreate,
  ): Promise<ImplementationPlanItem> {
    const { data } = await apiClient.post<ImplementationPlanItem>(
      gipApiPaths.planItems(projectId, planId),
      payload,
    )
    return data
  },

  /** `PATCH .../implementation-plans/{plan_id}/items/{item_id}` — правка строки. */
  async updateItem(
    projectId: string,
    planId: string,
    itemId: string,
    payload: ImplementationPlanItemUpdate,
  ): Promise<ImplementationPlanItem> {
    const { data } = await apiClient.patch<ImplementationPlanItem>(
      gipApiPaths.planItem(projectId, planId, itemId),
      payload,
    )
    return data
  },

  /** `DELETE .../implementation-plans/{plan_id}/items/{item_id}?reason=` — удалить строку (204). */
  async removeItem(
    projectId: string,
    planId: string,
    itemId: string,
    reason?: string | null,
  ): Promise<void> {
    await apiClient.delete(gipApiPaths.planItem(projectId, planId, itemId), {
      params: reason ? { reason } : undefined,
    })
  },
}
