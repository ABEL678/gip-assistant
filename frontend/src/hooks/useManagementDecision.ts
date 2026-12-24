import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { implementationPlanApi } from "@/api/implementationPlanApi"
import {
  releaseStageApi,
  type ImplementationPlanCreate,
  type ImplementationPlanItemCreate,
  type ImplementationPlanItemUpdate,
  type ImplementationPlanUpdate,
  type ManagementDecisionDraftCreate,
  type ManagementDecisionDraftUpdate,
} from "@/api/releaseStageApi"
import type { ProjectDecisionFilters } from "@/lib/managementDecisionsList"

export interface DecisionTransitionVariables {
  decisionId: string
  /** Основание перехода (необязательно, до 2000 символов) — в историю/журнал. */
  reason?: string | null
}

export function useStageDecisions(stageId: string) {
  return useQuery({
    queryKey: ["management-decisions", stageId],
    queryFn: () => releaseStageApi.fetchStageDecisions(stageId),
    enabled: !!stageId,
  })
}

/**
 * G-B08: проектный список ManagementDecision —
 * `GET /projects/{project_id}/management-decisions?status=&release_stage_id=`
 * (новые первыми; фильтры нормализует экран). Отдельный ключ от этапа
 * `["management-decisions", stageId]`, но под общим префиксом
 * `["management-decisions"]` — мутации инвалидируют и этап, и список.
 */
export function useProjectDecisions(
  projectId: string,
  filters: ProjectDecisionFilters = {},
) {
  const status = filters.status ?? ""
  const stageId = filters.release_stage_id ?? ""
  return useQuery({
    queryKey: ["management-decisions", "project", projectId, status, stageId],
    queryFn: () =>
      releaseStageApi.fetchProjectDecisions(projectId, {
        ...(status ? { status } : {}),
        ...(stageId ? { release_stage_id: stageId } : {}),
      }),
    enabled: !!projectId,
  })
}

/**
 * История переходов ManagementDecision (G-F04): `GET
 * /management-decisions/{id}/transitions`. Запрос идёт и для пустой истории —
 * раздел в карточке показывается всегда.
 */
export function useDecisionTransitions(decisionId: string) {
  return useQuery({
    queryKey: ["management-decision-transitions", decisionId],
    queryFn: () => releaseStageApi.fetchDecisionTransitions(decisionId),
    enabled: !!decisionId,
  })
}

function useInvalidateDecisions(stageId: string) {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: ["release-stage", stageId] })
    // Весь префикс: карточка этапа (`["management-decisions", stageId]`) и
    // проектный список (`["management-decisions", "project", ...]`).
    queryClient.invalidateQueries({ queryKey: ["management-decisions"] })
    // После перехода (и после ошибки: 409/400) история перечитывается —
    // карточка показывает фактический статус и фактическую историю сервера.
    queryClient.invalidateQueries({
      queryKey: ["management-decision-transitions"],
    })
    // send переводит активный план в sent (заморозка) — статус плана в
    // карточке тоже должен стать фактическим, а не остаться из кэша.
    queryClient.invalidateQueries({ queryKey: ["implementation-plans"] })
    // G-F05: read-only сквозной след читает планы под отдельным ключом
    // ("implementation-plans-trace") — перечитываем и его, иначе после
    // перехода решения он покажет устаревший статус плана.
    queryClient.invalidateQueries({ queryKey: ["implementation-plans-trace"] })
  }
}

export function useApproveDecision(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: ({ decisionId, reason }: DecisionTransitionVariables) =>
      releaseStageApi.approveDecision(decisionId, reason ?? null),
    onSettled: invalidate,
  })
}

export function useSendDecision(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: ({ decisionId, reason }: DecisionTransitionVariables) =>
      releaseStageApi.sendDecision(decisionId, reason ?? null),
    onSettled: invalidate,
  })
}

export function useUpdateDecisionStatus(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: ({
      decisionId,
      status,
      reason,
    }: DecisionTransitionVariables & {
      status: "implemented" | "verified"
    }) =>
      releaseStageApi.updateDecisionStatus(decisionId, status, reason ?? null),
    onSettled: invalidate,
  })
}

// ---------------------------------------------------------------------------
// Черновик решения (G-B08: POST / PATCH /projects/{id}/management-decisions)
// ---------------------------------------------------------------------------

export function useCreateDecisionDraft(projectId: string, stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: (payload: ManagementDecisionDraftCreate) =>
      releaseStageApi.createDecisionDraft(projectId, payload),
    onSettled: invalidate,
  })
}

export function useUpdateDecisionDraft(projectId: string, stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: ({
      decisionId,
      payload,
    }: {
      decisionId: string
      payload: ManagementDecisionDraftUpdate
    }) => releaseStageApi.updateDecisionDraft(projectId, decisionId, payload),
    onSettled: invalidate,
  })
}

// ---------------------------------------------------------------------------
// План реализации (G-B08/G-F04)
// ---------------------------------------------------------------------------

export function useDecisionPlans(projectId: string, decisionId: string) {
  return useQuery({
    queryKey: ["implementation-plans", decisionId],
    queryFn: () =>
      implementationPlanApi.listByDecision(projectId, decisionId),
    enabled: !!projectId && !!decisionId,
  })
}

/**
 * `GET /projects/{project_id}/implementation-plans/{plan_id}` — свежий план
 * со строками для формы редактирования (не из кэша списка).
 */
export function useImplementationPlan(
  projectId: string,
  planId: string,
  enabled = true,
) {
  return useQuery({
    queryKey: ["implementation-plan", projectId, planId],
    queryFn: () => implementationPlanApi.getById(projectId, planId),
    enabled: enabled && !!projectId && !!planId,
  })
}

function useInvalidatePlans(decisionId: string) {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: ["implementation-plans", decisionId] })
    // G-F05: после create/mark-ready/add/remove строк редактируемая секция и
    // read-only след должны показывать одни и те же фактические планы.
    queryClient.invalidateQueries({ queryKey: ["implementation-plans-trace"] })
    // Форма правки читает план отдельным GET — после любой мутации он тоже
    // устарел и должен перечитаться с сервера.
    queryClient.invalidateQueries({ queryKey: ["implementation-plan"] })
  }
}

export function useCreateImplementationPlan(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: (payload: ImplementationPlanCreate = {}) =>
      implementationPlanApi.create(projectId, decisionId, payload),
    onSettled: invalidate,
  })
}

export function useUpdateImplementationPlan(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: ({
      planId,
      payload,
    }: {
      planId: string
      payload: ImplementationPlanUpdate
    }) => implementationPlanApi.update(projectId, planId, payload),
    onSettled: invalidate,
  })
}

export function useMarkImplementationPlanReady(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: ({
      planId,
      reason,
    }: {
      planId: string
      reason?: string | null
    }) => implementationPlanApi.markReady(projectId, planId, reason ?? null),
    onSettled: invalidate,
  })
}

export function useAddImplementationPlanItem(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: ({
      planId,
      payload,
    }: {
      planId: string
      payload: ImplementationPlanItemCreate
    }) =>
      implementationPlanApi.addItem(projectId, planId, payload),
    onSettled: invalidate,
  })
}

export function useUpdateImplementationPlanItem(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: ({
      planId,
      itemId,
      payload,
    }: {
      planId: string
      itemId: string
      payload: ImplementationPlanItemUpdate
    }) => implementationPlanApi.updateItem(projectId, planId, itemId, payload),
    onSettled: invalidate,
  })
}

export function useRemoveImplementationPlanItem(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: ({
      planId,
      itemId,
    }: {
      planId: string
      itemId: string
    }) => implementationPlanApi.removeItem(projectId, planId, itemId),
    onSettled: invalidate,
  })
}
