import { apiClient } from "./client"

export interface Project {
  id: string
  name: string
  code: string
  stage: string
  client: string | null
  contract_number: string | null
  created_at: string
  updated_at: string
}

export type ProjectMemberRole = "gip" | "group_lead" | "observer"

/** Участник проекта (строка `project_members`): ФИО/email API пока не отдаёт. */
export interface ProjectMember {
  id: string
  project_id: string
  user_id: string
  role_in_project: ProjectMemberRole
  created_at: string | null
  updated_at: string | null
}

export const PROJECT_MEMBER_ROLE_LABELS: Record<ProjectMemberRole, string> = {
  gip: "ГИП проекта",
  group_lead: "Руководитель группы",
  observer: "Наблюдатель",
}

export const projectsApi = {
  async getAll(): Promise<Project[]> {
    const { data } = await apiClient.get<Project[]>("/projects")
    return data
  },

  async getById(id: string): Promise<Project> {
    const { data } = await apiClient.get<Project>(`/projects/${id}`)
    return data
  },

  /** Участники проекта (GET /projects/{id}/members) — источник для выбора RACI. */
  async getMembers(projectId: string): Promise<ProjectMember[]> {
    const { data } = await apiClient.get<ProjectMember[]>(
      `/projects/${projectId}/members`,
    )
    return data
  },
}
