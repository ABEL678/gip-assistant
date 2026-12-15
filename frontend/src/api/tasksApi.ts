import { apiClient } from "./client"

export type TaskStatus =
  | "NOT_STARTED"
  | "IN_PROGRESS"
  | "REVIEW"
  | "REWORK"
  | "DONE"
  | "CANCELLED"

export interface Task {
  id: string
  project_id: string
  title: string
  description: string | null
  // null — статус строки не распознан (терпимое чтение, решение M-3)
  status: TaskStatus | null
  status_raw: string | null
  // Приоритет 1–5; null — не задан (пакет 1 методик, шаг 1.1)
  priority: number | null
  assignee_id: string | null
  deadline: string | null
  section_code: string | null
  sort_order: number
  source: string
  created_at: string
  updated_at: string
}

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  NOT_STARTED: "Не начата",
  IN_PROGRESS: "В работе",
  REVIEW: "На проверке",
  REWORK: "Доработка",
  DONE: "Готово",
  CANCELLED: "Отменена",
}

export const TASK_STATUS_COLORS: Record<TaskStatus, string> = {
  NOT_STARTED: "bg-gray-100 text-gray-800",
  IN_PROGRESS: "bg-blue-100 text-blue-800",
  REVIEW: "bg-yellow-100 text-yellow-800",
  REWORK: "bg-orange-100 text-orange-800",
  DONE: "bg-green-100 text-green-800",
  CANCELLED: "bg-red-100 text-red-800",
}

/** Роль RACI в `raci_assignments` (R — существующий `assignee`, решение Д1). */
export type RaciRole = "accountable" | "consulted" | "informed"

export const RACI_ROLE_SHORT: Record<RaciRole, string> = {
  accountable: "A",
  consulted: "C",
  informed: "I",
}

export const RACI_ROLE_LABELS: Record<RaciRole, string> = {
  accountable: "A — отвечает за результат",
  consulted: "C — с ним консультируются",
  informed: "I — его информируют",
}

export interface RaciAssignment {
  id: string
  object_type: "task" | "backlog_item" | "decision"
  object_id: string
  role: RaciRole
  user_id: string | null
  section_code: string | null
  created_at: string | null
  updated_at: string | null
}

/** Автопредложение роли: **не сохранено**, ГИП утверждает его через PUT. */
export interface RaciProposal {
  role: RaciRole
  user_id: string | null
  section_code: string | null
  reason: string
}

export interface TaskRoles {
  task_id: string
  project_id: string
  /** R = `tasks.assignee_id` (решение владельца Д1). */
  responsible_id: string | null
  assignments: RaciAssignment[]
  suggestions: RaciProposal[]
}

/** Строка тела PUT /api/tasks/{id}/roles: у роли ровно один субъект. */
export interface RaciAssignmentInput {
  role: RaciRole
  user_id?: string | null
  section_code?: string | null
}

export const tasksApi = {
  async getByProject(
    projectId: string,
    params?: { limit?: number; offset?: number },
  ): Promise<Task[]> {
    const { data } = await apiClient.get<Task[]>(`/projects/${projectId}/tasks`, {
      params,
    })
    return data
  },

  async update(
    taskId: string,
    payload: Partial<
      Pick<Task, "title" | "description" | "status" | "deadline" | "section_code" | "priority">
    >,
  ): Promise<Task> {
    const { data } = await apiClient.patch<Task>(`/tasks/${taskId}`, payload)
    return data
  },

  async getById(taskId: string): Promise<Task> {
    const { data } = await apiClient.get<Task>(`/tasks/${taskId}`)
    return data
  },

  /** RACI-роли задачи: R + A/C/I + автопредложение (GET /tasks/{id}/roles). */
  async getTaskRoles(taskId: string): Promise<TaskRoles> {
    const { data } = await apiClient.get<TaskRoles>(`/tasks/${taskId}/roles`)
    return data
  },

  /** Заменить набор ролей задачи целиком (PUT /tasks/{id}/roles). 422 — инвариант. */
  async replaceTaskRoles(
    taskId: string,
    assignments: RaciAssignmentInput[],
  ): Promise<TaskRoles> {
    const { data } = await apiClient.put<TaskRoles>(`/tasks/${taskId}/roles`, {
      assignments,
    })
    return data
  },
}
