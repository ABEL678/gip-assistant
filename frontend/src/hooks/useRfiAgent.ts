import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { rfiAgentApi } from "@/api/rfiAgentApi"

const AGENT_LOG_LIMIT = 20

export function useRfiAgentOverdue(projectId: string) {
  return useQuery({
    queryKey: ["rfi-agent-overdue", projectId],
    queryFn: () => rfiAgentApi.fetchOverdue(projectId),
    enabled: !!projectId,
  })
}

export function useRfiAgentLog(projectId: string) {
  return useQuery({
    queryKey: ["rfi-agent-log", projectId],
    queryFn: () => rfiAgentApi.fetchLog(projectId, AGENT_LOG_LIMIT),
    enabled: !!projectId,
  })
}

export function useRunRfiAgent(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => rfiAgentApi.run(projectId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["rfis", projectId] })
      queryClient.invalidateQueries({ queryKey: ["rfi-proposals", projectId] })
      queryClient.invalidateQueries({
        queryKey: ["rfi-agent-overdue", projectId],
      })
      queryClient.invalidateQueries({ queryKey: ["rfi-agent-log", projectId] })
    },
  })
}
