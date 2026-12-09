import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { releaseStageApi } from "@/api/releaseStageApi"

export function useStageDecisions(stageId: string) {
  return useQuery({
    queryKey: ["management-decisions", stageId],
    queryFn: () => releaseStageApi.fetchStageDecisions(stageId),
    enabled: !!stageId,
  })
}

function useInvalidateDecisions(stageId: string) {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: ["release-stage", stageId] })
    queryClient.invalidateQueries({ queryKey: ["management-decisions", stageId] })
  }
}

export function useApproveDecision(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: (decisionId: string) =>
      releaseStageApi.approveDecision(decisionId),
    onSuccess: invalidate,
  })
}

export function useSendDecision(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: (decisionId: string) => releaseStageApi.sendDecision(decisionId),
    onSuccess: invalidate,
  })
}

export function useUpdateDecisionStatus(stageId: string) {
  const invalidate = useInvalidateDecisions(stageId)
  return useMutation({
    mutationFn: ({
      decisionId,
      status,
    }: {
      decisionId: string
      status: "implemented" | "verified"
    }) => releaseStageApi.updateDecisionStatus(decisionId, status),
    onSuccess: invalidate,
  })
}
