import { useMutation, useQueryClient } from "@tanstack/react-query"
import {
  assignmentApi,
  type AssignmentRequest,
  type AssignmentResult,
} from "@/api/assignmentApi"

/**
 * Задание сверху (Г11, §3.7): одна мутация на один объект.
 *
 * После отправки инвалидируется проект: если СОД применил задание, значение
 * придёт обычной синхронизацией — ГИП ничего не ждёт и не подставляет
 * значение сам (правда остаётся в СОД, §1.1).
 */
export function useSendAssignment(projectCode: string, projectId?: string) {
  const queryClient = useQueryClient()
  return useMutation<AssignmentResult, Error, AssignmentRequest>({
    mutationFn: (body) => assignmentApi.send(projectCode, body),
    onSuccess: () => {
      if (projectId) {
        queryClient.invalidateQueries({ queryKey: ["project", projectId] })
      }
    },
  })
}
