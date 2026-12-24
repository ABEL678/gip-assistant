import { useQuery } from "@tanstack/react-query"
import { implementationPlanApi } from "@/api/implementationPlanApi"

/**
 * G-F05: версии плана реализации решения этапа (только чтение) — для
 * сквозного следа на карточке ManagementDecision. Ключ отдельный от мутаций
 * плана, чтобы чтение следа не зависело от экранов редактирования.
 */
export function useDecisionPlans(projectId: string, decisionId: string) {
  return useQuery({
    queryKey: ["implementation-plans-trace", projectId, decisionId],
    queryFn: () => implementationPlanApi.listByDecision(projectId, decisionId),
    enabled: !!projectId && !!decisionId,
  })
}
