import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  tasksApi,
  type RaciAssignmentInput,
  type Task,
  type TaskRoles,
} from "@/api/tasksApi"

export function useTasks(projectId: string) {
  return useQuery({
    queryKey: ["tasks", projectId],
    queryFn: () => tasksApi.getByProject(projectId, { limit: 1000, offset: 0 }),
    enabled: !!projectId,
  })
}

export function useUpdateTask(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      taskId,
      payload,
    }: {
      taskId: string
      payload: Partial<
        Pick<
          Task,
          "title" | "description" | "status" | "deadline" | "section_code" | "priority"
        >
      >
    }) => tasksApi.update(taskId, payload),
    onSuccess: () => {
      // Кэш задач проекта (TaskList)
      queryClient.invalidateQueries({ queryKey: ["tasks", projectId] })
      // Кэш задач пары (страница «МЕХ → АР(КЖ)»)
      queryClient.invalidateQueries({ queryKey: ["cross-task-tasks"] })
      // Кэш матрицы (цвет ячейки может измениться)
      queryClient.invalidateQueries({ queryKey: ["matrix", projectId] })
      // Проекция Эйзенхауэра считается из priority/deadline — пересчитать
      queryClient.invalidateQueries({ queryKey: ["priority-matrix", projectId] })
    },
  })
}

/** RACI-роли задачи (R + A/C/I + автопредложение); запрос — по раскрытию блока. */
export function useTaskRoles(taskId: string | null) {
  return useQuery({
    queryKey: ["task-roles", taskId],
    queryFn: () => tasksApi.getTaskRoles(taskId!),
    enabled: !!taskId,
  })
}

/** Утверждение набора ролей (PUT): замена целиком, ответ — новый набор. */
export function useReplaceTaskRoles(taskId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (assignments: RaciAssignmentInput[]) =>
      tasksApi.replaceTaskRoles(taskId, assignments),
    onSuccess: (data: TaskRoles) => {
      queryClient.setQueryData(["task-roles", taskId], data)
    },
  })
}
