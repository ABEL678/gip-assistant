import { apiClient } from "./client"
import type { StageType } from "./releaseStageApi"

/**
 * Уровень периметра данных проекта (backend `DataSecurityLevel`, G-B01).
 * `null` в `ProjectRead` — «не задан» (fail-closed), не зелёный.
 */
export type DataSecurityLevel = "green" | "yellow" | "red"

export interface Project {
  id: string
  name: string
  code: string
  stage: string
  /** Фактический код нечитаемой стадии (терпимый список, API.md §GET /api/projects). */
  stage_raw?: string | null
  client: string | null
  contract_number: string | null
  data_security_level?: DataSecurityLevel | null
  created_at: string
  updated_at: string
}

/** Тело POST /api/projects (API.md §POST /api/projects). */
export interface ProjectCreate {
  name: string
  code: string
  stage: StageType
  client?: string | null
  contract_number?: string | null
  data_security_level?: DataSecurityLevel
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

  /** Создать проект (201). Занятый код — 409, вне перечня ролей — 403. */
  async create(payload: ProjectCreate): Promise<Project> {
    const { data } = await apiClient.post<Project>("/projects", payload)
    return data
  },
}
