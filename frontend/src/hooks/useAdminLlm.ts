import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  type LLMCallLogParams,
  type LLMSettingsCreate,
  type LLMSettingsUpdate,
  createLlmSettings,
  getLlmCallLog,
  getLlmProviders,
  getLlmSettings,
  getLlmStatus,
  switchLlmProvider,
  updateLlmSettings,
} from "@/api/adminLlmApi"

export const ADMIN_LLM_KEYS = {
  status: ["admin-llm", "status"] as const,
  providers: ["admin-llm", "providers"] as const,
  settings: ["admin-llm", "settings"] as const,
}

export function useLlmStatus() {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.status,
    queryFn: getLlmStatus,
  })
}

export function useLlmProviders() {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.providers,
    queryFn: getLlmProviders,
  })
}

export function useLlmSettings() {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.settings,
    queryFn: getLlmSettings,
  })
}

/** Журнал вызовов LLM (T16): страница по фильтрам `project_id`/`outcome`. */
export function useLlmCallLog(params: LLMCallLogParams) {
  return useQuery({
    queryKey: ["admin-llm", "calls", params] as const,
    queryFn: () => getLlmCallLog(params),
  })
}

export function useSwitchLlmProvider() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (settingsId: string) => switchLlmProvider(settingsId),
    onSuccess: () => {
      // Префикс `admin-llm` обновляет статус, настройки и журнал вызовов.
      queryClient.invalidateQueries({ queryKey: ["admin-llm"] })
    },
  })
}

export function useCreateLlmSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: LLMSettingsCreate) => createLlmSettings(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-llm"] })
    },
  })
}

export function useUpdateLlmSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      settingsId,
      payload,
    }: {
      settingsId: string
      payload: LLMSettingsUpdate
    }) => updateLlmSettings(settingsId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-llm"] })
    },
  })
}
