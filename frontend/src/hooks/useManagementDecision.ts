import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  releaseStageApi,
  type ImplementationPlanCreate,
  type ImplementationPlanItemCreate,
} from "@/api/releaseStageApi"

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
    queryClient.invalidateQueries({ queryKey: ["management-decisions", stageId] })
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
// План реализации (G-B08/G-F04)
// ---------------------------------------------------------------------------

export function useDecisionPlans(projectId: string, decisionId: string) {
  return useQuery({
    queryKey: ["implementation-plans", decisionId],
    queryFn: () =>
      releaseStageApi.fetchImplementationPlans(projectId, decisionId),
    enabled: !!projectId && !!decisionId,
  })
}

function useInvalidatePlans(decisionId: string) {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: ["implementation-plans", decisionId] })
    // G-F05: после create/mark-ready/add/remove строк редактируемая секция и
    // read-only след должны показывать одни и те же фактические планы.
    queryClient.invalidateQueries({ queryKey: ["implementation-plans-trace"] })
  }
}

export function useCreateImplementationPlan(
  projectId: string,
  decisionId: string,
) {
  const invalidate = useInvalidatePlans(decisionId)
  return useMutation({
    mutationFn: (payload: ImplementationPlanCreate = {}) =>
      releaseStageApi.createImplementationPlan(projectId, decisionId, payload),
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
    }) => releaseStageApi.markImplementationPlanReady(projectId, planId, reason ?? null),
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
      releaseStageApi.addImplementationPlanItem(projectId, planId, payload),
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
    }) => releaseStageApi.removeImplementationPlanItem(projectId, planId, itemId),
    onSettled: invalidate,
  })
}
