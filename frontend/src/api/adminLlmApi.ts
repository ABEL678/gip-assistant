import { apiClient } from "./client"

// ====== Типы ======

export type LLMProviderName = "qwen" | "openai_compatible"

/**
 * Размещение LLM-endpoint (backend `LLMProviderPlacement`, G-B01).
 * `null` в `LLMSettingsRead` — не задано (неизвестно), не «локальный».
 */
export type LLMProviderPlacement = "local" | "external"

export interface LLMSettingsRead {
  id: string
  provider: LLMProviderName
  model_name: string
  base_url: string | null
  /** G-B01: `LLMSettingsRead.placement` (nullable) — контур исполнения модели. */
  placement?: LLMProviderPlacement | null
  api_key_last4: string | null
  params: Record<string, unknown>
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

/**
 * Ответ `GET /api/admin/llm/status`. `placement` backend в этом DTO не
 * отдаёт (см. `application/dto/admin_llm.py::LLMStatusRead`) — контур
 * берётся из активной строки `LLMSettingsRead`, иначе «неизвестно».
 */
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
  placement?: LLMProviderPlacement | null
  params?: Record<string, unknown>
  api_key?: string | null
}

export interface LLMSettingsUpdate {
  provider?: LLMProviderName
  model_name?: string
  base_url?: string | null
  placement?: LLMProviderPlacement | null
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
