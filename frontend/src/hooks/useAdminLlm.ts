import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  type LLMSettingsCreate,
  type LLMSettingsUpdate,
  createLlmSettings,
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

/**
 * `options.enabled` — для блоков рядом с ИИ-предложениями: админские
 * эндпоинты запрашиваются только у администратора (иначе 403 и лишний шум).
 */
export function useLlmStatus(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.status,
    queryFn: getLlmStatus,
    enabled: options?.enabled ?? true,
  })
}

export function useLlmProviders(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.providers,
    queryFn: getLlmProviders,
    enabled: options?.enabled ?? true,
  })
}

export function useLlmSettings() {
  return useQuery({
    queryKey: ADMIN_LLM_KEYS.settings,
    queryFn: getLlmSettings,
  })
}

export function useSwitchLlmProvider() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (settingsId: string) => switchLlmProvider(settingsId),
    onSuccess: () => {
      // Смена активного провайдера меняет статус и список настроек.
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
