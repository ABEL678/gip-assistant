import { apiClient } from "./client"
import { normalizeCallLogParams } from "@/lib/llmCallLog"

// ====== Типы ======

export type LLMProviderName = "qwen" | "openai_compatible" | "mock"

/** Исход вызова LLM в журнале (T16). */
export type LLMCallOutcome = "ok" | "refused" | "error"

/** Уровень чувствительности проекта на момент вызова. */
export type LLMSensitivityLevel = "green" | "yellow" | "red"

/**
 * Запись журнала вызовов LLM (`GET /admin/llm/calls`): только метаданные.
 * `provider`/`model_name`/`sensitivity`/`project_id` могут быть `null`
 * (например, при `settings_unavailable` или после удаления проекта).
 */
export interface LLMCallLogRead {
  id: string
  project_id: string | null
  provider: LLMProviderName | null
  model_name: string | null
  sensitivity: LLMSensitivityLevel | null
  outcome: LLMCallOutcome
  reason: string | null
  created_at: string
}

export interface LLMCallLogPage {
  items: LLMCallLogRead[]
  total: number
  limit: number
  offset: number
}

export interface LLMCallLogParams {
  project_id?: string
  outcome?: LLMCallOutcome
  limit?: number
  offset?: number
}

export interface LLMSettingsRead {
  id: string
  provider: LLMProviderName
  model_name: string
  base_url: string | null
  api_key_last4: string | null
  params: Record<string, unknown>
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

export interface LLMStatusRead {
  provider: LLMProviderName | null
  model_name: string | null
  is_active: boolean
  updated_at: string | null
  healthy: boolean
}

export interface LLMSettingsCreate {
  provider: LLMProviderName
  model_name: string
  base_url?: string | null
  params?: Record<string, unknown>
  api_key?: string | null
}

export interface LLMSettingsUpdate {
  provider?: LLMProviderName
  model_name?: string
  base_url?: string | null
  params?: Record<string, unknown>
  /** Пустая строка = «не менять ключ». */
  api_key?: string | null
}

// ====== API-клиент ======

export async function getLlmStatus(): Promise<LLMStatusRead> {
  const { data } = await apiClient.get<LLMStatusRead>("/admin/llm/status")
  return data
}

export async function switchLlmProvider(
  settingsId: string,
): Promise<LLMSettingsRead> {
  const { data } = await apiClient.post<LLMSettingsRead>("/admin/llm/switch", {
    settings_id: settingsId,
  })
  return data
}

export async function getLlmProviders(): Promise<LLMSettingsRead[]> {
  const { data } = await apiClient.get<LLMSettingsRead[]>("/admin/llm/providers")
  return data
}

export async function getLlmSettings(): Promise<LLMSettingsRead[]> {
  const { data } = await apiClient.get<LLMSettingsRead[]>("/admin/llm/settings")
  return data
}

export async function createLlmSettings(
  payload: LLMSettingsCreate,
): Promise<LLMSettingsRead> {
  const { data } = await apiClient.post<LLMSettingsRead>(
    "/admin/llm/settings",
    payload,
  )
  return data
}

export async function updateLlmSettings(
  settingsId: string,
  payload: LLMSettingsUpdate,
): Promise<LLMSettingsRead> {
  const { data } = await apiClient.put<LLMSettingsRead>(
    `/admin/llm/settings/${settingsId}`,
    payload,
  )
  return data
}

export async function getLlmCallLog(
  params: LLMCallLogParams = {},
): Promise<LLMCallLogPage> {
  const { data } = await apiClient.get<LLMCallLogPage>("/admin/llm/calls", {
    // undefined/пустые значения не уходят в query (offset=0 — default backend).
    params: normalizeCallLogParams(params),
  })
  return data
}
