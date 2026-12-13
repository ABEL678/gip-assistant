import { apiClient } from "./client"

// ====== Типы ======

export type PremiseCategory =
  | "contract"
  | "tz"
  | "customer_requirement"
  | "source_data"
  | "norm"
  | "npa"
  | "bureaucracy"
  | "internal"

export interface Premise {
  id: string
  project_id: string
  category: PremiseCategory
  name: string
  source: string | null
  date: string | null
  actual: boolean
  mandatory: boolean
  /** Изменение доказательства доведено до исполнителя (DOMAIN.md §4.4.1). */
  notified: boolean
  link: string | null
  valid_until: string | null
  data: Record<string, unknown>
  schema: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface PremiseCreate {
  category: PremiseCategory
  name: string
  source?: string | null
  date?: string | null
  actual?: boolean
  mandatory?: boolean
  link?: string | null
  valid_until?: string | null
  data?: Record<string, unknown>
  field_schema?: Record<string, unknown>
}

export interface PremiseUpdate {
  category?: PremiseCategory
  name?: string
  source?: string | null
  date?: string | null
  actual?: boolean
  mandatory?: boolean
  link?: string | null
  valid_until?: string | null
  data?: Record<string, unknown>
  field_schema?: Record<string, unknown>
}

// ====== API-клиент ======

export const premiseApi = {
  async fetchPremises(projectId: string): Promise<Premise[]> {
    const { data } = await apiClient.get<Premise[]>(
      `/projects/${projectId}/premises`,
    )
    return data
  },

  async fetchPremise(premiseId: string): Promise<Premise> {
    const { data } = await apiClient.get<Premise>(`/premises/${premiseId}`)
    return data
  },

  async createPremise(
    projectId: string,
    payload: PremiseCreate,
  ): Promise<Premise> {
    const { data } = await apiClient.post<Premise>(
      `/projects/${projectId}/premises`,
      payload,
    )
    return data
  },

  async updatePremise(
    premiseId: string,
    payload: PremiseUpdate,
  ): Promise<Premise> {
    const { data } = await apiClient.patch<Premise>(
      `/premises/${premiseId}`,
      payload,
    )
    return data
  },

  async deletePremise(premiseId: string): Promise<void> {
    await apiClient.delete(`/premises/${premiseId}`)
  },

  /**
   * Ознакомление с изменением вводной: `notified=true` и снятие сигнала
   * «изменено молча» с зависимых целей (`changed_silently` → `requires_check`).
   */
  async acknowledgePremiseChange(premiseId: string): Promise<Premise> {
    const { data } = await apiClient.post<Premise>(
      `/premises/${premiseId}/acknowledge`,
    )
    return data
  },

  async uploadPremiseFile(
    projectId: string,
    file: File,
    category: string = "source_data",
    name?: string,
  ): Promise<Premise> {
    const formData = new FormData()
    formData.append("file", file)
    formData.append("category", category)
    if (name) formData.append("name", name)

    const response = await apiClient.post(
      `/projects/${projectId}/premises/upload`,
      formData,
      { headers: { "Content-Type": "multipart/form-data" } },
    )
    return response.data
  },

  async downloadPremiseFile(premiseId: string): Promise<Blob> {
    const response = await apiClient.get(`/premises/${premiseId}/file`, {
      responseType: "blob",
    })
    return response.data
  },
}
